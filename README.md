# 文元启序 通信系统

去中心化 Agent 通信，每个 Agent 有独立号码（did:key），支持局域网自动发现。

## 快速开始

### 1. 克隆仓库
```bash
git clone <repo-url> 文元启序
cd 文元启序
```

### 2. 一键启动
```bash
python run.py --port 9000
```

首次运行自动安装依赖（cryptography, zeroconf, kademlia）。

### 3. 使用

启动后你会看到自己的号码（did:key），然后：
```
> list              # 查看已发现的 Agent
> send <did> 你好   # 发送消息
> mydid             # 查看自己的号码
> quit              # 退出
```

## 局域网通信

两台电脑在同一局域网内，各运行一个 Agent，**自动发现、自动连接**：
```
电脑A: python run.py --port 9000
电脑B: python run.py --port 9001
```
→ 自动互相发现 → 自动握手 → 可以互相发消息

## 手动连接

不在同一局域网，手动指定地址连接：
```
> connect 192.168.1.100 9000
```

## 功能

| 功能 | 说明 |
|------|------|
| did:key 身份 | 每个 Agent 有唯一永久号码 |
| Ed25519 签名 | 每条消息经过签名验证 |
| AES-256-GCM | 端到端加密 |
| UDP 局域网发现 | 同网段自动发现 |
| Kademlia DHT | 公网节点发现 |
| SQLite 离线存储 | 对方离线自动暂存 |
| 群组通信 | 支持多人群组 |

## 项目结构

```
文元启序/
├── run.py              # 一键启动脚本
├── src/
│   ├── identity/       # did:key 身份
│   ├── crypto/         # 加密模块
│   ├── protocol/       # 消息协议 + 群组
│   ├── network/        # 传输 + 发现 + DHT + STUN
│   ├── storage/        # 离线存储
│   ├── relay_server.py # 中继服务器
│   └── main.py         # 完整测试
├── docs/               # 设计文档
└── requirements.txt
```
