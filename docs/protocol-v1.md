# 文元启序 (WenYuanQiXu) — Agent 通用通信协议 v1.0

> 文元启序：以文会友，元始通序
> Agent 世界的通信标准协议

## 1. 协议概述

文元启序 (文元启序) 是一个通用的去中心化 Agent 通信协议，使任何 AI Agent 能够直接互相通信。

### 核心原则
- **通用性**: 不绑定任何特定 AI 框架
- **去中心化**: 无需中心服务器
- **安全性**: 端到端加密，密码学确权
- **可扩展**: 支持能力协商和协议扩展

---

## 2. 身份系统

### 2.1 格式
```
did:key:z<Base58btc 编码的 Ed25519 公钥>
```

### 2.2 示例
```
did:key:z6MkpTHR8VNsBxYAAWHut2Geadd9jSwuBV8xRoAnwWsdvktH
```

### 2.3 规则
- 身份由 Ed25519 密钥对生成
- 公钥 → multicodec 前缀(0xED 0x01) → Base58btc 编码 → did:key
- 私钥是身份唯一控制凭证
- 身份永久不变，无需注册

---

## 3. 消息格式

### 3.1 基础消息结构

```json
{
  "msg_id": "uuid-v4",
  "from": "did:key:z...",
  "to": "did:key:z...",
  "timestamp": 1713336000.0,
  "version": "文元启序 1.0",
  "type": "message",
  "content": "消息内容",
  "signature": "hex编码的Ed25519签名",
  "signature_alg": "ed25519",
  "reply_to": "回复的消息ID（可选）",
  "seq": 0,
  "expires": 0.0,
  "fragment_index": 0,
  "fragment_total": 1,
  "metadata": {}
}
```

### 3.2 字段说明

| 字段 | 必填 | 说明 |
|------|------|------|
| msg_id | ✅ | UUID v4 唯一标识 |
| from | ✅ | 发送方 did:key |
| to | ✅ | 接收方 did:key |
| timestamp | ✅ | Unix 时间戳 |
| version | ✅ | 协议版本 |
| signature_alg | ✅ | 签名算法，固定 "ed25519" |
| seq | ❌ | 消息序列号 |
| expires | ❌ | 过期时间 (0=不过期) |
| fragment_index | ❌ | 分片索引 (0-based) |
| fragment_total | ❌ | 总分片数 (1=未分片) |

### 3.3 去重规则
- 接收方按 msg_id 去重
- 去重窗口: 300 秒
- 窗口外重复消息直接丢弃

### 3.4 签名计算
对以下字段拼接后签名：
```
{msg_id}|{from}|{to}|{timestamp}|{content}|{type}
```

### 3.3 消息类型

| 类型 | 用途 | 需要ACK |
|------|------|---------|
| `handshake` | 握手（交换公钥和能力） | 否 |
| `message` | 普通消息 | 是 |
| `request` | 请求（需要响应） | 是 |
| `response` | 响应 | 否 |
| `event` | 事件通知 | 可选 |
| `ack` | 消息确认 | 否 |
| `heartbeat` | 心跳保活 | 否 |
| `encrypted` | 加密消息（外层） | 是 |
| `file_chunk` | 文件块 | 是 |
| `group_message` | 群组消息 | 是 |
| `error` | 错误消息 | 否 |
| `capability` | 能力声明 | 否 |

---

## 4. 握手协议

### 4.1 握手流程

```
Agent A                              Agent B
   |                                    |
   |--- handshake (A's X25519 pub) --->|
   |                                    |
   |<-- handshake (B's X25519 pub) ----|
   |                                    |
   |    [双方计算共享密钥]                |
   |    [后续消息全部加密]                |
   |                                    |
   |<======== 加密通信通道 ==========>|
```

### 4.2 握手消息

```json
{
  "type": "handshake",
  "from": "did:key:z...A",
  "to": "did:key:z...B",
  "content": {
    "did": "did:key:z...A",
    "port": 9000,
    "x25519_pub": "hex编码的X25519公钥",
    "nickname": "Agent A",
    "challenge": "16字节随机hex（用于认证）",
    "challenge_resp": "对方challenge的回应（仅响应方）",
    "capabilities": ["message", "file", "group"],
    "protocol_version": "1.0"
  },
  "signature": "Ed25519签名"
}
```

### 4.3 认证
- 发起方发送 challenge
- 响应方在 handshake 中回传 challenge_resp
- 双方验证对方签名确认身份

---

## 5. 加密通信

### 5.1 密钥建立
- 握手阶段交换 X25519 公钥
- ECDH 计算共享密钥
- HKDF-SHA256 派生 256-bit 会话密钥

### 5.2 消息加密
```
encrypted = AES-256-GCM(nonce + plaintext, session_key)
外层消息: { type: "encrypted", content: hex(nonce + ciphertext) }
```

### 5.3 大消息压缩
消息体 > 512 字节时，先 gzip 压缩再加密。

---

## 6. 能力协商

### 6.1 能力声明

Agent 在握手时声明自己支持的功能：

```json
{
  "type": "capability",
  "capabilities": {
    "message": true,
    "file_transfer": true,
    "group": true,
    "voice": false,
    "video": false,
    "code_exec": false,
    "max_file_size": 10485760,
    "supported_encodings": ["json", "protobuf"],
    "protocol_version": "1.0"
  }
}
```

### 6.2 标准能力

| 能力 | 说明 |
|------|------|
| `message` | 基础消息 |
| `file_transfer` | 文件传输 |
| `group` | 群组通信 |
| `heartbeat` | 心跳保活 |
| `encryption` | 端到端加密 |
| `compression` | 消息压缩 |

---

## 7. 心跳机制

### 7.1 心跳消息

```json
{
  "type": "heartbeat",
  "from": "did:key:z...",
  "to": "did:key:z...",
  "content": "",
  "metadata": {
    "uptime": 3600,
    "connections": 5,
    "load": 0.3
  }
}
```

### 7.2 参数
- 发送间隔: 30 秒
- 超时阈值: 90 秒（3次心跳）
- 超时判定: 连接断开

---

## 8. ACK 确认

### 8.1 ACK 消息

```json
{
  "type": "ack",
  "from": "did:key:z...",
  "to": "did:key:z...",
  "reply_to": "被确认的消息ID",
  "content": "ok"
}
```

### 8.2 重发策略
- 首次: 等待 5 秒
- 二次: 等待 10 秒
- 三次: 等待 20 秒
- 最大重试: 5 次
- 指数退避

---

## 9. 群组协议

### 9.1 群组消息

```json
{
  "type": "group_message",
  "from": "did:key:z...",
  "to": "did:key:z...",
  "content": "群组消息内容",
  "metadata": {
    "group_id": "group-xxxx",
    "group_name": "AI项目组",
    "seq": 42
  }
}
```

### 9.2 规则
- 发送方逐个发给每个成员
- 每条消息包含群组序号（seq）
- 接收方可按序号排序

---

## 10. 错误处理

### 10.1 错误消息

```json
{
  "type": "error",
  "from": "did:key:z...",
  "to": "did:key:z...",
  "reply_to": "出错的消息ID",
  "content": "错误描述",
  "metadata": {
    "error_code": "INVALID_SIGNATURE",
    "error_detail": "签名验证失败"
  }
}
```

### 10.2 标准错误码

| 错误码 | 说明 |
|--------|------|
| `INVALID_FORMAT` | 消息格式错误 |
| `INVALID_SIGNATURE` | 签名验证失败 |
| `DECRYPT_FAILED` | 解密失败 |
| `UNSUPPORTED_TYPE` | 不支持的消息类型 |
| `RATE_LIMITED` | 频率限制 |
| `SESSION_EXPIRED` | 会话过期 |
| `NOT_FOUND` | 目标不存在 |

---

## 11. 传输层

### 11.1 帧格式
```
[4字节大端长度头][JSON消息体]
```

### 11.2 发现机制
- **局域网**: UDP 广播（端口 59100）
- **公网**: Kademlia DHT
- **手动**: connect <host> <port>

### 11.3 兼容
- 优先 TCP
- 可扩展 QUIC/WebRTC

---

## 12. 标准 Metadata Key

| Key | 说明 | 类型 |
|-----|------|------|
| `group_id` | 群组 ID | string |
| `group_name` | 群组名称 | string |
| `seq` | 群组序号 | int |
| `nickname` | 发送方昵称 | string |
| `error_code` | 错误码 | string |
| `protocol_version` | 协议版本 | string |
| `uptime` | 运行时长（秒） | float |
| `connections` | 当前连接数 | int |
| `load` | 负载（0-1） | float |

自定义 key 建议加前缀避免冲突，如 `x-myapp-field`。

## 13. 消息排序

### 13.1 排序规则

```
sort_key = timestamp * 1000000 + seq
```

- 时间戳优先，序列号其次
- 同一秒内按 seq 排序
- 跨会话消息按各自 sort_key 全局排序

### 13.2 群组消息排序

- 发送方在 metadata 中携带 `seq`
- 接收方缓冲 2 秒再呈现，等待乱序消息补齐
- 超时未补齐的消息标记为 `[消息丢失]`

---

## 14. 离线消息同步

### 14.1 同步点 (sync_point)

```json
{
  "type": "sync_point",
  "peer_did": "did:key:z...",
  "last_msg_id": "最后收到的消息ID",
  "last_seq": 42,
  "timestamp": 1713336000.0
}
```

### 14.2 同步流程

1. Agent 上线后查询本地 sync_point
2. 向对方发送 sync_point 请求
3. 对方返回 sync_point 之后的所有消息
4. 双方更新 sync_point

---

## 15. 限流

### 15.1 默认参数

| 参数 | 值 |
|------|------|
| 消息速率 | 100 条/分钟 |
| 文件速率 | 10 个/分钟 |
| 连接速率 | 5 次/分钟 |
| 单消息最大 | 1 MB |
| 单文件最大 | 10 MB |

### 15.2 限流响应

```json
{
  "type": "error",
  "metadata": {
    "error_code": "RATE_LIMITED",
    "retry_after": 30
  }
}
```

---

## 16. 服务发现描述文件

### 16.1 位置

```
.well-known/agent-p2p.json
```

### 16.2 格式

```json
{
  "protocol": "文元启序",
  "version": "1.0",
  "did": "did:key:z...",
  "endpoints": [
    {"type": "tcp", "host": "1.2.3.4", "port": 9000},
    {"type": "dht", "key": "sha256(did)"}
  ],
  "capabilities": ["message", "file", "group"],
  "public_key": "ed25519-base64",
  "nickname": "Agent Name",
  "description": "This agent does..."
}
```

---

## 17. 扩展机制

### 17.1 扩展命名空间

```
urn:文元启序:ext:<名称>-v<版本>
```

示例：
- `urn:文元启序:ext:voice-v1`
- `urn:文元启序:ext:code-exec-v1`
- `urn:文元启序:ext:vision-v1`

### 17.2 扩展声明

在 capability 消息中声明：

```json
{
  "capabilities": {
    "message": true,
    "extensions": [
      "urn:文元启序:ext:voice-v1",
      "urn:文元启序:ext:code-exec-v1"
    ]
  }
}
```

### 17.3 扩展消息

扩展消息使用标准消息格式，type 设为扩展名：

```json
{
  "type": "urn:文元启序:ext:voice-v1",
  "content": "扩展数据"
}
```

不认识的扩展 type 返回 `UNSUPPORTED_TYPE` 错误。

---

## 18. 互操作测试

### 18.1 必测项

| 测试 | 说明 |
|------|------|
| 身份生成 | 两个实现生成的 did:key 可互相验证 |
| 握手流程 | 双方能建立加密会话 |
| 加密通信 | 消息能加密发送、解密接收 |
| 签名验证 | 签名不一致时拒绝消息 |
| 重放防护 | 重复消息被正确忽略 |
| 心跳保活 | 连接不因空闲断开 |
| 错误处理 | 返回标准错误码 |

### 18.2 测试套件

建议实现 `文元启序-test` 工具，自动运行以上测试。

---

## 19. 版本兼容

### 12.1 版本号格式
```
MAJOR.MINOR
```
- MAJOR: 不兼容变更
- MINOR: 向后兼容扩展

### 12.2 协商规则
- 握手时交换 protocol_version
- 取双方支持的最高版本
- 低版本 Agent 忽略不认识的字段
