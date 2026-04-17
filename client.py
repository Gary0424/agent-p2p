#!/usr/bin/env python3
"""
文元启序 客户端 - 增强版
支持昵称、时间戳、消息状态、断线重连
"""
import sys, os, asyncio, json, logging, time, getpass, readline
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'src'))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.WARNING)

from identity.identity import Identity
from protocol.message import Message, MessageType
from network.transport import P2PServer, P2PClient, P2PConnection
from network.discovery import LocalDiscovery
from storage.offline import OfflineStorage
from crypto.session import SessionCrypto

SERVER_HOST = "124.221.194.56"
SERVER_PORT = 9000

# ANSI 颜色
C_RESET = "\033[0m"
C_GREEN = "\033[92m"
C_BLUE = "\033[94m"
C_YELLOW = "\033[93m"
C_RED = "\033[91m"
C_GRAY = "\033[90m"
C_BOLD = "\033[1m"


class Client:
    """增强版客户端"""

    def __init__(self, nickname: str = "", port: int = 0):
        self.nickname = nickname or getpass.getuser()
        self.identity = Identity()
        self.port = port
        self.server = P2PServer("0.0.0.0", port)
        self.server.on_message(self._handle_incoming)
        self.storage = OfflineStorage()
        self.session_crypto = SessionCrypto(self.identity.private_key)
        self.local_discovery = None
        self._connections = {}
        self._pending_ack = {}
        self._running = True
        self._nicknames = {}  # did -> nickname

    @property
    def did(self):
        return self.identity.did

    @property
    def short_did(self):
        return f"{self.did[:20]}...{self.did[-8:]}"

    def _ts(self, t=None):
        """格式化时间"""
        return datetime.fromtimestamp(t or time.time()).strftime("%H:%M:%S")

    def _peer_name(self, did):
        """获取对方昵称"""
        return self._nicknames.get(did, f"{did[:15]}...")

    async def start(self):
        self.port = await self.server.start()

        # 加载身份
        id_path = os.path.expanduser("~/.agent-p2p/identity.json")
        if os.path.exists(id_path):
            self.identity = Identity.load(id_path)
        else:
            self.identity.save(id_path)

        # 重新初始化加密
        self.session_crypto = SessionCrypto(self.identity.private_key)

        # 启动本地发现
        self.local_discovery = LocalDiscovery(self.did, self.port)
        self.local_discovery.on_peer_discovered(self._on_peer_found)
        await self.local_discovery.start()

    async def stop(self):
        self._running = False
        if self.local_discovery:
            await self.local_discovery.stop()
        for c in self._connections.values():
            await c.close()
        self.storage.close()
        await self.server.stop()

    async def _on_peer_found(self, peer_did, host, port):
        print(f"\n{C_GREEN}  📡 发现 Agent: {peer_did[:25]}...{C_RESET}")
        await self._connect(host, port)

    async def _handle_incoming(self, conn):
        await self._recv_loop(conn)

    async def _recv_loop(self, conn):
        while conn.is_connected and self._running:
            data = await conn.receive()
            if data is None:
                break
            await self._on_message(conn, data)

    async def _connect(self, host, port):
        for c in self._connections.values():
            if c.is_connected and c.peer_address == f"{host}:{port}":
                return True
        conn = await P2PClient.connect(host, port)
        if not conn:
            return False

        x25519_pub = self.session_crypto.get_public_bytes().hex()
        hs = Message(
            from_did=self.did, to_did="unknown",
            type=MessageType.HANDSHAKE,
            content=json.dumps({
                "did": self.did, "port": self.port,
                "x25519_pub": x25519_pub,
                "nickname": self.nickname,
                "challenge": os.urandom(16).hex(),
            })
        )
        hs.signature = self.identity.sign(hs.to_signed_bytes()).hex()
        await conn.send(hs.to_json().encode())
        conn._handler_task = asyncio.create_task(self._recv_loop(conn))
        return True

    async def _on_message(self, conn, raw_data):
        try:
            msg = Message.from_json(raw_data.decode())
        except:
            return
        if not msg.is_valid():
            return

        if msg.type == MessageType.HANDSHAKE:
            await self._handle_handshake(conn, msg)
            return

        if msg.type == MessageType.ACK:
            if msg.reply_to in self._pending_ack:
                self._pending_ack[msg.reply_to].set()
            return

        # 解密
        content = msg.content
        if msg.type == MessageType.ENCRYPTED:
            try:
                decrypted = self.session_crypto.decrypt(msg.from_did, bytes.fromhex(msg.content))
                try:
                    import gzip
                    decrypted = gzip.decompress(decrypted)
                except:
                    pass
                inner = Message.from_json(decrypted.decode())
                content = inner.content
                msg.type = inner.type
            except:
                content = "[无法解密]"

        peer = self._peer_name(msg.from_did)
        ts = self._ts(msg.timestamp)
        tag = "🔐" if "encrypted" in str(msg.type).lower() else "📨"

        if msg.type == "group_message":
            group_name = msg.metadata.get("group_name", "群组")
            print(f"\n  {C_BLUE}{tag} [{group_name}] {peer} {C_GRAY}{ts}{C_RESET}")
            print(f"     {content}")
        else:
            print(f"\n  {C_BLUE}{tag} {peer} {C_GRAY}{ts}{C_RESET}")
            print(f"     {content}")

        # 持久化
        self.storage.save_message(msg.msg_id, msg.from_did, self.did,
                                  str(msg.type), content, msg.type == MessageType.ENCRYPTED)

        # ACK
        ack = Message(from_did=self.did, to_did=msg.from_did,
                      type=MessageType.ACK, reply_to=msg.msg_id, content="ok")
        ack.signature = self.identity.sign(ack.to_signed_bytes()).hex()
        await conn.send(ack.to_json().encode())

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

            display = f"{nickname} ({peer[:15]}...)" if nickname else f"{peer[:25]}..."
            print(f"\n{C_GREEN}  🤝 已连接: {display}{C_RESET}")

            if not conn.is_client:
                reply = Message(
                    from_did=self.did, to_did=peer,
                    type=MessageType.HANDSHAKE,
                    content=json.dumps({
                        "did": self.did, "port": self.port,
                        "x25519_pub": self.session_crypto.get_public_bytes().hex(),
                        "nickname": self.nickname,
                        "challenge": os.urandom(16).hex(),
                        "challenge_resp": info.get("challenge", ""),
                    })
                )
                reply.signature = self.identity.sign(reply.to_signed_bytes()).hex()
                await conn.send(reply.to_json().encode())

            # 推送离线消息
            pending = self.storage.get_pending(peer)
            if pending:
                print(f"  {C_YELLOW}📤 推送 {len(pending)} 条离线消息{C_RESET}")
                for item in pending:
                    m = Message(from_did=self.did, to_did=peer,
                               type=MessageType.MESSAGE, content=item["encrypted_content"])
                    m.signature = self.identity.sign(m.to_signed_bytes()).hex()
                    if self.session_crypto.has_session(peer):
                        encrypted = self.session_crypto.encrypt(peer, m.to_json().encode())
                        outer = Message(from_did=self.did, to_did=peer,
                                       type=MessageType.ENCRYPTED, content=encrypted.hex())
                        outer.signature = self.identity.sign(outer.to_signed_bytes()).hex()
                        await conn.send(outer.to_json().encode())
                    else:
                        await conn.send(m.to_json().encode())
                    self.storage.mark_sent(item["msg_id"])
        except Exception as e:
            print(f"  {C_RED}握手失败: {e}{C_RESET}")

    def _extract_pubkey(self, did):
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            a = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
            n = 0
            for c in did.replace("did:key:z", ""): n = n * 58 + a.index(c)
            raw = n.to_bytes((n.bit_length() + 7) // 8, 'big') if n > 0 else b''
            return Ed25519PublicKey.from_public_bytes(raw[2:])
        except:
            return None

    def _make_msg(self, to_did, content, msg_type="message"):
        import gzip
        inner = Message(from_did=self.did, to_did=to_did, type=msg_type, content=content)
        inner.signature = self.identity.sign(inner.to_signed_bytes()).hex()

        if self.session_crypto.has_session(to_did):
            raw = inner.to_json().encode()
            if len(raw) > 512:
                raw = gzip.compress(raw)
            encrypted = self.session_crypto.encrypt(to_did, raw)
            outer = Message(from_did=self.did, to_did=to_did,
                           type=MessageType.ENCRYPTED, content=encrypted.hex())
            outer.signature = self.identity.sign(outer.to_signed_bytes()).hex()
            return outer
        return inner

    async def send(self, to_did, content):
        """发送消息"""
        msg = self._make_msg(to_did, content)
        conn = self._connections.get(to_did)
        if conn and conn.is_connected:
            ok = await conn.send(msg.to_json().encode())
            if ok:
                ts = self._ts()
                tag = "🔐" if msg.type == MessageType.ENCRYPTED else "📨"
                print(f"  {C_GREEN}{tag} {ts} 已发送{C_RESET}")
                return True
        else:
            self.storage.store(msg.msg_id, to_did, self.did, content)
            print(f"  {C_YELLOW}💤 已暂存（对方离线）{C_RESET}")
            return True
        return False

    def print_help(self):
        print(f"""
{C_BOLD}═══════════════════════════════════════{C_RESET}
{C_BOLD}  文元启序 客户端{C_RESET}
{C_BOLD}═══════════════════════════════════════{C_RESET}
{C_GREEN}  号码{C_RESET}: {self.short_did}
{C_GREEN}  昵称{C_RESET}: {self.nickname}
{C_GREEN}  端口{C_RESET}: {self.port}
{C_GREEN}  连接{C_RESET}: {len(self._connections)} 个
{C_BOLD}═══════════════════════════════════════{C_RESET}
{C_GRAY}命令:{C_RESET}
  connect <host> <port>   连接 Agent
  send <did> <消息>       发送消息
  list                    查看连接
  peers                   查看已发现的 Agent
  nick <did> <name>       设置昵称
  history                 查看历史
  info                    查看自己的信息
  help                    帮助
  quit                    退出
{C_BOLD}═══════════════════════════════════════{C_RESET}
""")


async def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=SERVER_HOST)
    parser.add_argument("--port", type=int, default=SERVER_PORT)
    parser.add_argument("--nick", default="")
    parser.add_argument("--listen", type=int, default=0)
    args = parser.parse_args()

    nickname = args.nick or input(f"{C_BOLD}你的昵称: {C_RESET}").strip() or getpass.getuser()

    client = Client(nickname=nickname, port=args.listen)
    await client.start()
    client.print_help()

    # 自动连接服务器
    print(f"  {C_GRAY}连接服务器 {args.host}:{args.port}...{C_RESET}")
    await client._connect(args.host, args.port)
    await asyncio.sleep(1)

    loop = asyncio.get_event_loop()
    while client._running:
        try:
            prompt = f"{C_GREEN}{client.nickname}{C_RESET}> "
            line = await loop.run_in_executor(None, input, prompt)
            line = line.strip()
            if not line:
                continue

            parts = line.split(maxsplit=1)
            cmd = parts[0].lower()

            if cmd == "quit":
                break
            elif cmd == "help" or cmd == "?":
                client.print_help()
            elif cmd == "info":
                print(f"  号码: {client.did}")
                print(f"  昵称: {client.nickname}")
                print(f"  连接: {len(client._connections)}")
                print(f"  会话: {len(client.session_crypto._sessions)}")
                hist = client.storage.get_history(limit=1000)
                print(f"  历史: {len(hist)} 条")
            elif cmd == "list":
                if not client._connections:
                    print(f"  {C_GRAY}无连接{C_RESET}")
                for did, conn in client._connections.items():
                    name = client._peer_name(did)
                    status = "🟢" if conn.is_connected else "🔴"
                    print(f"  {status} {name} ({conn.peer_address})")
            elif cmd == "peers":
                peers = client.local_discovery.peers if client.local_discovery else {}
                if not peers:
                    print(f"  {C_GRAY}未发现其他 Agent{C_RESET}")
                for did, info in peers.items():
                    print(f"  📡 {did[:30]}... {info['host']}:{info['port']}")
            elif cmd == "connect":
                args2 = parts[1].split() if len(parts) > 1 else []
                if len(args2) != 2:
                    print(f"  用法: connect <host> <port>")
                    continue
                ok = await client._connect(args2[0], int(args2[1]))
                if not ok:
                    print(f"  {C_RED}连接失败{C_RESET}")
            elif cmd == "send":
                args2 = parts[1].split(maxsplit=1) if len(parts) > 1 else []
                if len(args2) != 2:
                    print(f"  用法: send <did> <消息>")
                    continue
                await client.send(args2[0], args2[1])
            elif cmd == "nick":
                args2 = parts[1].split(maxsplit=1) if len(parts) > 1 else []
                if len(args2) == 2:
                    client._nicknames[args2[0]] = args2[1]
                    print(f"  ✅ 昵称已设置")
                else:
                    print(f"  用法: nick <did> <昵称>")
            elif cmd == "history":
                hist = client.storage.get_history(limit=20)
                if not hist:
                    print(f"  {C_GRAY}无历史消息{C_RESET}")
                for h in reversed(hist):
                    ts = datetime.fromtimestamp(h["created_at"]).strftime("%m-%d %H:%M")
                    enc = "🔐" if h["is_encrypted"] else "  "
                    peer = h["from_did"][:15] + "..."
                    print(f"  {C_GRAY}{ts}{C_RESET} {enc} {peer}: {h['content'][:50]}")
            else:
                # 如果输入不带命令，尝试发给第一个连接
                if client._connections:
                    first_peer = list(client._connections.keys())[0]
                    await client.send(first_peer, line)
                else:
                    print(f"  {C_GRAY}输入 help 查看命令{C_RESET}")

        except (EOFError, KeyboardInterrupt):
            break
        except Exception as e:
            print(f"  {C_RED}错误: {e}{C_RESET}")

    await client.stop()
    print(f"\n  {C_GRAY}已断开{C_RESET}")


if __name__ == "__main__":
    asyncio.run(main())
