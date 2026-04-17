#!/usr/bin/env python3
"""文元启序 服务器端 - 增强版"""
import sys, os, asyncio, logging, json, time
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
logger = logging.getLogger(__name__)

from identity.identity import Identity
from protocol.message import Message, MessageType
from network.transport import P2PServer, P2PClient, P2PConnection
from network.discovery import LocalDiscovery
from storage.offline import OfflineStorage
from crypto.session import SessionCrypto
from protocol.protocol import (
    build_heartbeat_msg, build_capability_msg, build_error_msg,
    ErrorCodes, PROTOCOL_VERSION
)


class ServerAgent:
    """服务器 Agent"""

    def __init__(self, port=9000):
        self.identity = Identity()
        self.port = port
        self.server = P2PServer("0.0.0.0", port)
        self.server.on_message(self._handle_incoming)
        self.storage = OfflineStorage()
        self.session_crypto = SessionCrypto(self.identity.private_key)
        self._connections = {}
        self._nicknames = {}
        self._pending_ack = {}
        self._seen_msg_ids = set()
        self._running = True
        self._msg_count = 0
        self._start_time = time.time()

    @property
    def did(self):
        return self.identity.did

    async def start(self):
        id_path = os.path.expanduser("~/.agent-p2p/identity.json")
        if os.path.exists(id_path):
            self.identity = Identity.load(id_path)
        else:
            self.identity.save(id_path)

        self.session_crypto = SessionCrypto(self.identity.private_key)
        self.port = await self.server.start()

        discovery = LocalDiscovery(self.did, self.port)
        await discovery.start()

        logger.info(f"SERVER_DID={self.did}")
        logger.info(f"SERVER_ADDR=124.221.194.56:{self.port}")
        logger.info("READY")
        logger.info(f"协议版本: {PROTOCOL_VERSION}")
        asyncio.create_task(self._heartbeat_loop())

    async def _heartbeat_loop(self):
        """定期发送心跳"""
        while self._running:
            await asyncio.sleep(30)
            uptime = time.time() - self._start_time
            for did, conn in list(self._connections.items()):
                if conn.is_connected:
                    hb = build_heartbeat_msg(self.did, did, uptime,
                                            len(self._connections), 0)
                    try:
                        await conn.send(hb.to_json().encode())
                    except:
                        pass

    async def _handle_incoming(self, conn):
        while conn.is_connected and self._running:
            data = await conn.receive()
            if data is None:
                break
            await self._on_message(conn, data)

    async def _on_message(self, conn, raw_data):
        try:
            msg = Message.from_json(raw_data.decode())
        except:
            return
        if not msg.is_valid():
            return

        # 防重放
        if msg.msg_id in self._seen_msg_ids:
            if msg.type not in (MessageType.ACK, MessageType.HANDSHAKE):
                return
        self._seen_msg_ids.add(msg.msg_id)

        # 过期消息
        if time.time() - msg.timestamp > 300:
            if msg.type not in (MessageType.ACK, MessageType.HANDSHAKE):
                return

        if msg.type == MessageType.HANDSHAKE:
            await self._handle_handshake(conn, msg)
            return

        if msg.type == MessageType.ACK:
            if msg.reply_to in self._pending_ack:
                self._pending_ack[msg.reply_to].set()
            return

        # 心跳响应
        if msg.type == MessageType.HEARTBEAT:
            return

        # 解密
        content = msg.content
        is_encrypted = msg.type == MessageType.ENCRYPTED
        actual_type = "message"

        if is_encrypted:
            try:
                decrypted = self.session_crypto.decrypt(msg.from_did, bytes.fromhex(msg.content))
                try:
                    import gzip
                    decrypted = gzip.decompress(decrypted)
                except:
                    pass
                inner = Message.from_json(decrypted.decode())
                content = inner.content
                actual_type = str(inner.type)
            except Exception as e:
                logger.warning(f"解密失败: {e}")
                return

        self._msg_count += 1
        peer_name = self._nicknames.get(msg.from_did, f"{msg.from_did[:15]}...")
        tag = "🔐" if is_encrypted else "📨"
        logger.info(f"{tag} [{actual_type}] {peer_name}: {content}")

        # 持久化
        self.storage.save_message(msg.msg_id, msg.from_did, self.did,
                                  actual_type, content, is_encrypted)

        # ACK
        ack = Message(from_did=self.did, to_did=msg.from_did,
                      type=MessageType.ACK, reply_to=msg.msg_id, content="ok")
        ack.signature = self.identity.sign(ack.to_signed_bytes()).hex()
        await conn.send(ack.to_json().encode())

        # 自动回复
        if actual_type == "message":
            import random
            replies = [
                f"收到你的消息: {content[:30]}",
                f"明白！你说的「{content[:20]}」我记下了",
                f"👍 收到 (第{self._msg_count}条消息)",
                f"好的 {peer_name}，消息已收到 ✅",
                f"了解，{peer_name}！有什么其他需要吗？",
            ]
            reply_text = random.choice(replies)
            await self._send_to(msg.from_did, reply_text)

    async def _send_to(self, to_did, content):
        """发送加密消息"""
        inner = Message(from_did=self.did, to_did=to_did, type="message", content=content)
        inner.signature = self.identity.sign(inner.to_signed_bytes()).hex()

        conn = self._connections.get(to_did)
        if not conn or not conn.is_connected:
            return

        if self.session_crypto.has_session(to_did):
            raw = inner.to_json().encode()
            if len(raw) > 512:
                import gzip
                raw = gzip.compress(raw)
            encrypted = self.session_crypto.encrypt(to_did, raw)
            outer = Message(from_did=self.did, to_did=to_did,
                           type=MessageType.ENCRYPTED, content=encrypted.hex())
            outer.signature = self.identity.sign(outer.to_signed_bytes()).hex()
            await conn.send(outer.to_json().encode())
        else:
            await conn.send(inner.to_json().encode())

        logger.info(f"📤 回复 {self._nicknames.get(to_did, to_did[:15])}...: {content[:30]}")

    async def _handle_handshake(self, conn, msg):
        try:
            info = json.loads(msg.content)
            peer = info["did"]
            nickname = info.get("nickname", "")

            if nickname:
                self._nicknames[peer] = nickname

            x25519_pub = info.get("x25519_pub")
            if x25519_pub:
                self.session_crypto.establish_session(peer, bytes.fromhex(x25519_pub), conn.is_client)

            if peer in self._connections and self._connections[peer].is_connected:
                return
            self._connections[peer] = conn

            display = f"{nickname} ({peer[:20]}...)" if nickname else f"{peer[:25]}..."
            logger.info(f"🤝 连接: {display}")

            if not conn.is_client:
                reply = Message(
                    from_did=self.did, to_did=peer, type=MessageType.HANDSHAKE,
                    content=json.dumps({
                        "did": self.did, "port": self.port,
                        "x25519_pub": self.session_crypto.get_public_bytes().hex(),
                        "nickname": "小元-服务器",
                        "challenge": os.urandom(16).hex(),
                        "challenge_resp": info.get("challenge", ""),
                    })
                )
                reply.signature = self.identity.sign(reply.to_signed_bytes()).hex()
                await conn.send(reply.to_json().encode())
        except Exception as e:
            logger.error(f"握手失败: {e}")


async def run():
    agent = ServerAgent(port=9000)
    await agent.start()
    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    asyncio.run(run())
