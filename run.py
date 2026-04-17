#!/usr/bin/env python3
"""
文元启序 - 安装和运行脚本
一键启动 Agent，自动连接其他节点
"""
import subprocess
import sys
import os

def install():
    """安装依赖"""
    print("📦 安装依赖...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q",
                           "cryptography", "zeroconf", "kademlia"])
    print("✅ 依赖安装完成")

def run(port=9000, bootstrap=None):
    """启动 Agent"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    src_dir = os.path.join(script_dir, "src")

    if not os.path.exists(src_dir):
        print("❌ 未找到 src 目录，请确保在 agent-p2p 根目录运行")
        return

    sys.path.insert(0, src_dir)
    import asyncio
    from identity.identity import Identity
    from protocol.message import Message, MessageType
    from network.transport import P2PServer, P2PClient, P2PConnection
    from network.discovery import LocalDiscovery
    from storage.offline import OfflineStorage
    import json, logging

    logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')
    logger = logging.getLogger(__name__)

    class InteractiveAgent:
        """交互式 Agent"""

        def __init__(self):
            self.identity = Identity()
            self.port = port
            self.server = P2PServer("0.0.0.0", port)
            self.server.on_message(self._handle_incoming)
            self.storage = OfflineStorage()
            self.local_discovery = None
            self._connections = {}
            self._running = True

        @property
        def did(self):
            return self.identity.did

        async def start(self):
            self.port = await self.server.start()
            self.local_discovery = LocalDiscovery(self.did, self.port)
            self.local_discovery.on_peer_discovered(self._on_peer_found)
            await self.local_discovery.start()

            # 保存身份
            id_path = os.path.expanduser("~/.agent-p2p/identity.json")
            self.identity.save(id_path)

            print(f"\n{'=' * 60}")
            print(f"  🔧 文元启序 已启动")
            print(f"{'=' * 60}")
            print(f"你的号码: {self.did}")
            print(f"监听端口: {self.port}")
            print(f"{'=' * 60}")
            print("命令:")
            print("  list              - 查看已发现的 Agent")
            print("  connect <host> <port>  - 手动连接")
            print("  send <did> <message>   - 发送消息")
            print("  mydid             - 查看自己的号码")
            print("  quit              - 退出")
            print(f"{'=' * 60}\n")

        async def _on_peer_found(self, peer_did, host, port):
            await self._connect(host, port)

        async def _connect(self, host, port):
            for c in self._connections.values():
                if c.is_connected and c.peer_address == f"{host}:{port}":
                    return True
            conn = await P2PClient.connect(host, port)
            if not conn: return False
            from protocol.message import Message, MessageType
            import json
            hs = Message(from_did=self.did, to_did="unknown",
                        type=MessageType.HANDSHAKE,
                        content=json.dumps({"did": self.did, "port": self.port}))
            hs.signature = self.identity.sign(hs.to_signed_bytes()).hex()
            await conn.send(hs.to_json().encode())
            conn._handler_task = asyncio.create_task(self._recv_loop(conn))
            return True

        async def _recv_loop(self, conn):
            while conn.is_connected and self._running:
                data = await conn.receive()
                if data is None: break
                await self._on_message(conn, data)

        async def _on_message(self, conn, raw_data):
            from protocol.message import Message, MessageType
            try: msg = Message.from_json(raw_data.decode())
            except: return
            if not msg.is_valid(): return

            if msg.type == MessageType.HANDSHAKE:
                await self._handle_handshake(conn, msg); return

            if msg.type == MessageType.ACK:
                print(f"  ✅ 消息已送达")
                return

            print(f"\n  📨 {msg.from_did[:25]}...: {msg.content}")

            # 自动 ACK
            ack = Message(from_did=self.did, to_did=msg.from_did,
                         type=MessageType.ACK, reply_to=msg.msg_id, content="ok")
            ack.signature = self.identity.sign(ack.to_signed_bytes()).hex()
            await conn.send(ack.to_json().encode())

        async def _handle_handshake(self, conn, msg):
            import json
            try:
                info = json.loads(msg.content)
                peer = info["did"]
                self._connections[peer] = conn
                print(f"  🤝 已连接: {peer[:30]}...")
                if not conn.is_client:
                    reply = Message(from_did=self.did, to_did=peer,
                                   type=MessageType.HANDSHAKE,
                                   content=json.dumps({"did": self.did, "port": self.port}))
                    reply.signature = self.identity.sign(reply.to_signed_bytes()).hex()
                    await conn.send(reply.to_json().encode())
            except: pass

        async def stop(self):
            self._running = False
            if self.local_discovery: await self.local_discovery.stop()
            for c in self._connections.values(): await c.close()
            self.storage.close()
            await self.server.stop()

    async def interactive():
        agent = InteractiveAgent()
        await agent.start()

        loop = asyncio.get_event_loop()
        while True:
            try:
                line = await loop.run_in_executor(None, input, "> ")
                parts = line.strip().split(maxsplit=1)
                if not parts: continue
                cmd = parts[0].lower()

                if cmd == "quit": break
                elif cmd == "mydid": print(f"  {agent.did}")
                elif cmd == "list":
                    peers = agent.local_discovery.peers if agent.local_discovery else {}
                    if not peers: print("  未发现其他 Agent")
                    for did, info in peers.items():
                        print(f"  {did[:30]}... {info['host']}:{info['port']}")
                elif cmd == "connect":
                    args = parts[1].split() if len(parts) > 1 else []
                    if len(args) != 2: print("  用法: connect <host> <port>"); continue
                    ok = await agent._connect(args[0], int(args[1]))
                    print(f"  {'✅ 连接成功' if ok else '❌ 连接失败'}")
                elif cmd == "send":
                    args = parts[1].split(maxsplit=1) if len(parts) > 1 else []
                    if len(args) != 2: print("  用法: send <did> <message>"); continue
                    from protocol.message import Message, MessageType
                    msg = Message(from_did=agent.did, to_did=args[0],
                                 type=MessageType.MESSAGE, content=args[1])
                    msg.signature = agent.identity.sign(msg.to_signed_bytes()).hex()
                    conn = agent._connections.get(args[0])
                    if conn and conn.is_connected:
                        await conn.send(msg.to_json().encode())
                        print(f"  ✅ 已发送")
                    else:
                        agent.storage.store(msg.msg_id, args[0], agent.did, args[1])
                        print(f"  💤 对方离线，已暂存")
                else:
                    print(f"  未知命令: {cmd}")
            except (EOFError, KeyboardInterrupt): break
            except Exception as e: print(f"  错误: {e}")

        await agent.stop()

    asyncio.run(interactive())

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="文元启序 通信系统")
    parser.add_argument("command", nargs="?", default="run", choices=["install", "run"])
    parser.add_argument("--port", type=int, default=9000)
    args = parser.parse_args()

    if args.command == "install":
        install()
    else:
        # 检查依赖
        try:
            import cryptography, zeroconf
        except ImportError:
            install()
        run(port=args.port)
