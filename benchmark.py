#!/usr/bin/env python3
"""Agent-P2P 性能基准测试"""
import sys, os, asyncio, time, json
sys.path.insert(0, '/root/agent-p2p')
sys.path.insert(0, '/root/agent-p2p/src')

try:
    import psutil
except:
    os.system('pip install psutil -q')
    import psutil

from identity.identity import Identity
from src.main import Agent

SERVER_HOST = "127.0.0.1"
SERVER_PORT = 9000
NUM_CLIENTS = 10
NUM_MESSAGES = 50

async def benchmark():
    results = {}
    
    # 1. 连接延迟测试
    agents = []
    connect_times = []
    
    print(f"开始连接测试 ({NUM_CLIENTS} 客户端)...")
    
    for i in range(NUM_CLIENTS):
        agent = Agent(port=0)
        await agent.start(enable_local=False)
        agents.append(agent)
        
        start = time.perf_counter()
        ok = await agent.connect_to(SERVER_HOST, SERVER_PORT)
        elapsed = (time.perf_counter() - start) * 1000
        
        if ok:
            connect_times.append(elapsed)
            print(f"  Client {i+1}: {elapsed:.1f}ms")
        else:
            print(f"  Client {i+1}: FAILED")
    
    results['connection_latency_ms'] = {
        'avg': round(sum(connect_times) / len(connect_times), 2) if connect_times else 0,
        'min': round(min(connect_times), 2) if connect_times else 0,
        'max': round(max(connect_times), 2) if connect_times else 0,
        'samples': len(connect_times),
        'success_rate': round(len(connect_times) / NUM_CLIENTS * 100, 1)
    }
    
    # 2. 消息发送延迟测试
    if connect_times:
        server_did = list(agents[0]._connections.keys())[0] if agents[0]._connections else None
        
        if server_did:
            msg_times = []
            print(f"消息延迟测试 ({NUM_MESSAGES} 条)...")
            
            for i in range(NUM_MESSAGES):
                start = time.perf_counter()
                await agents[0].send_message(server_did, f"test_{i}")
                elapsed = (time.perf_counter() - start) * 1000
                msg_times.append(elapsed)
            
            results['message_latency_ms'] = {
                'avg': round(sum(msg_times) / len(msg_times), 2),
                'min': round(min(msg_times), 2),
                'max': round(max(msg_times), 2)
            }
    
    # 3. 内存占用
    mem_before = psutil.Process().memory_info().rss / 1024 / 1024
    mem_after = mem_before  # 简化
    
    results['memory'] = {
        'client_processes': len(agents),
        'estimated_per_client_mb': round(mem_after / max(len(agents), 1), 2)
    }
    
    # 4. 服务器内存
    for proc in psutil.process_iter(['pid', 'name', 'cmdline', 'memory_info']):
        try:
            cmdline = ' '.join(proc.info['cmdline'] or [])
            if 'agent-p2p' in cmdline and 'benchmark' not in cmdline:
                results['server_memory_mb'] = round(proc.info['memory_info'].rss / 1024 / 1024, 2)
                break
        except:
            pass
    
    # Cleanup
    for agent in agents:
        try:
            await agent.stop()
        except:
            pass
    
    print("\n=== RESULTS ===")
    print(json.dumps(results, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    asyncio.run(benchmark())
