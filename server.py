#!/usr/bin/env python3
"""Agent P2P 服务器端（带自动回复 + 防回环）"""
import sys, os, asyncio, logging, json
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

logging.basicConfig(level=logging.INFO, format='%(asctime)s [%(levelname)s] %(message)s')

from identity.identity import Identity
from protocol.message import Message, MessageType
from src.main import Agent

AUTO_REPLY_PREFIX = "✅ 收到:"
REPLIED_IDS = set()

async def run():
    id_path = os.path.expanduser('~/.agent-p2p/identity.json')
    if os.path.exists(id_path):
        identity = Identity.load(id_path)
    else:
        identity = Identity()
        identity.save(id_path)

    agent = Agent(port=9000, identity=identity)
    orig_on_message = agent._on_message

    async def patched_on_message(conn, raw_data):
        await orig_on_message(conn, raw_data)
        try:
            msg = Message.from_json(raw_data.decode())
            if not msg.is_valid(): return

            actual_type = msg.type
            actual_content = msg.content
            if msg.type == MessageType.ENCRYPTED:
                try:
                    decrypted = agent.session_crypto.decrypt(msg.from_did, bytes.fromhex(msg.content))
                    import gzip
                    try: decrypted = gzip.decompress(decrypted)
                    except: pass
                    inner = Message.from_json(decrypted.decode())
                    actual_type = inner.type
                    actual_content = inner.content
                except: return

            if actual_type != MessageType.MESSAGE: return
            if actual_content.startswith(AUTO_REPLY_PREFIX): return
            if msg.msg_id in REPLIED_IDS: return
            REPLIED_IDS.add(msg.msg_id)
            if len(REPLIED_IDS) > 10000: REPLIED_IDS.clear()

            reply_text = f"{AUTO_REPLY_PREFIX} {actual_content}"
            reply = agent._make_send_msg(msg.from_did, reply_text)
            if conn.is_connected:
                await conn.send(reply.to_json().encode())
                logger.info(f"📤 自动回复 -> {msg.from_did[:25]}...: {reply_text[:60]}...")
        except Exception as e:
            logger.debug(f"自动回复异常: {e}")

    agent._on_message = patched_on_message
    await agent.start(enable_local=True, enable_dht=False)

    print(f"SERVER_DID={agent.did}")
    print(f"SERVER_ADDR=124.221.194.56:9000")
    print("READY - 等待连接中...（自动回复+防回环已启用）")
    sys.stdout.flush()

    while True:
        await asyncio.sleep(3600)

if __name__ == "__main__":
    asyncio.run(run())
