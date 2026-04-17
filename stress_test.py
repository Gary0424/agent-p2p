#!/usr/bin/env python3
"""Agent-P2P 压力测试 - 高并发场景"""
import sys, os, asyncio, time, json, random, string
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
NUM_CLIENTS = 50
MESSAGES_PER_CLIENT = 20

def random_msg(length=50):
    return ''.join(random.choices(string.ascii_letters + string.digits, k=length))

async def stress_test():
    results = {
        'test_config': {
            'clients': NUM_CLIENTS,
            'messages_per_client': MESSAGES_PER_CLIENT
        }
    }
    
    # Memory before
    mem_before = psutil.Process().memory_info().rss / 1024 / 1024
    
    # Server memory before stress
    for proc in psutil.process_iter(['pid', 'cmdline', 'memory_info']):
        try:
            cmdline = ' '.join(proc.info['cmdline'] or [])
            if 'agent-p2p' in cmdline and 'server.py' in cmdline:
                results['server_memory_before_mb'] = round(proc.info['memory_info'].rss / 1024 / 1024, 2)
                break
        except:
            pass
    
    print(f"Starting stress test: {NUM_CLIENTS} clients...")
    start_time = time.time()
    
    # Create and connect all clients
    agents = []
    connect_times = []
    failed = 0
    
    for i in range(NUM_CLIENTS):
        agent = Agent(port=0)
        await agent.start(enable_local=False)
        
        t0 = time.perf_counter()
        ok = await agent.connect_to(SERVER_HOST, SERVER_PORT)
        elapsed = (time.perf_counter() - t0) * 1000
        
        if ok:
            agents.append(agent)
            connect_times.append(elapsed)
            if (i + 1) % 10 == 0:
                print(f"  Connected {i+1}/{NUM_CLIENTS}")
        else:
            failed += 1
            await agent.stop()
    
    total_connect_time = time.time() - start_time
    
    results['connection'] = {
        'total_time_sec': round(total_connect_time, 2),
        'avg_ms': round(sum(connect_times) / len(connect_times), 2) if connect_times else 0,
        'min_ms': round(min(connect_times), 2) if connect_times else 0,
        'max_ms': round(max(connect_times), 2) if connect_times else 0,
        'success': len(connect_times),
        'failed': failed,
        'success_rate': round(len(connect_times) / NUM_CLIENTS * 100, 1)
    }
    
    # Message throughput test
    if agents:
        server_did = list(agents[0]._connections.keys())[0]
        
        msg_start = time.time()
        msg_times = []
        msg_count = 0
        
        for batch in range(5):
            tasks = []
            for agent in agents[:10]:  # 10 active senders
                for _ in range(MESSAGES_PER_CLIENT // 5):
                    t0 = time.perf_counter()
                    task = agent.send_message(server_did, random_msg(100))
                    tasks.append((task, t0))
            
            for task, t0 in tasks:
                try:
                    await task
                    elapsed = (time.perf_counter() - t0) * 1000
                    msg_times.append(elapsed)
                    msg_count += 1
                except:
                    pass
            await asyncio.sleep(0.1)
        
        msg_total_time = time.time() - msg_start
        
        results['messaging'] = {
            'total_messages': msg_count,
            'total_time_sec': round(msg_total_time, 2),
            'throughput_msg_per_sec': round(msg_count / max(msg_total_time, 0.01), 1),
            'avg_latency_ms': round(sum(msg_times) / len(msg_times), 2) if msg_times else 0,
            'min_ms': round(min(msg_times), 2) if msg_times else 0,
            'max_ms': round(max(msg_times), 2) if msg_times else 0
        }
    
    # Memory after
    mem_after = psutil.Process().memory_info().rss / 1024 / 1024
    
    # Server memory after stress
    for proc in psutil.process_iter(['pid', 'cmdline', 'memory_info']):
        try:
            cmdline = ' '.join(proc.info['cmdline'] or [])
            if 'agent-p2p' in cmdline and 'server.py' in cmdline:
                results['server_memory_after_mb'] = round(proc.info['memory_info'].rss / 1024 / 1024, 2)
                break
        except:
            pass
    
    results['memory'] = {
        'client_total_mb': round(mem_after - mem_before, 2),
        'per_client_kb': round((mem_after - mem_before) / len(agents) * 1024, 2) if agents else 0,
        'server_delta_mb': round(results.get('server_memory_after_mb', 0) - results.get('server_memory_before_mb', 0), 2)
    }
    
    # Cleanup
    for agent in agents:
        try:
            await agent.stop()
        except:
            pass
    
    print("\n=== STRESS TEST RESULTS ===")
    print(json.dumps(results, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    asyncio.run(stress_test())
