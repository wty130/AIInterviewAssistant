# Redis 入门教程（合并版）

> 来源：https://gitee.com/mood6666/introduction-to-redis
> 合并日期：2026-07-08

---

# Redis 入门教程大纲

> **目标**：用最短的时间建立对 Redis 的整体认知，掌握核心功能与典型使用场景。

---

## 第一章 Redis 是什么

- 1.1 一句话理解 Redis：基于内存的键值数据库
- 1.2 Redis 能解决什么问题（缓存、会话、排行榜、消息队列……）
- 1.3 Redis vs MySQL —— 什么时候该用 Redis
- 1.4 Redis 的整体架构概览（单线程模型、内存 + 持久化）

## 第二章 快速安装与启动

- 2.1 Linux / macOS 安装（源码编译 & 包管理器）
- 2.2 Windows 安装（WSL / Docker）
- 2.3 Docker 一键启动（推荐）
- 2.4 连接 Redis：redis-cli 基本操作
- 2.5 可视化工具推荐（RedisInsight / Another Redis Desktop Manager）

## 第三章 五大基础数据类型

> 这是 Redis 的核心，每种类型用「是什么 → 常用命令 → 典型场景」三步讲清。

- 3.1 String（字符串）
  - SET / GET / INCR / EXPIRE
  - 场景：缓存、计数器、分布式锁
- 3.2 Hash（哈希）
  - HSET / HGET / HGETALL
  - 场景：存储对象（用户信息、商品详情）
- 3.3 List（列表）
  - LPUSH / RPUSH / LPOP / LRANGE
  - 场景：消息队列、最新动态列表
- 3.4 Set（集合）
  - SADD / SMEMBERS / SINTER / SUNION
  - 场景：标签系统、共同好友、去重
- 3.5 Sorted Set（有序集合）
  - ZADD / ZRANGE / ZRANK / ZSCORE
  - 场景：排行榜、延迟队列

## 第四章 三个进阶数据类型（了解即可）

- 4.1 Bitmap —— 签到统计、布隆过滤器基础
- 4.2 HyperLogLog —— 海量数据基数统计（UV 统计）
- 4.3 Stream —— Redis 原生消息队列

## 第五章 Key 管理与过期策略

- 5.1 Key 的命名规范（业务:对象:id）
- 5.2 EXPIRE / TTL / PERSIST —— 给 Key 设置生命周期
- 5.3 过期删除策略：惰性删除 + 定期删除
- 5.4 内存淘汰策略（maxmemory-policy）概览

## 第六章 持久化：数据不丢失的秘密

- 6.1 RDB 快照 —— 定时拍照
- 6.2 AOF 日志 —— 逐条记录
- 6.3 RDB vs AOF 对比与选择建议
- 6.4 混合持久化（Redis 4.0+）

## 第七章 常见应用场景实战

- 7.1 缓存穿透、缓存击穿、缓存雪崩 —— 三大经典问题与解决方案
- 7.2 分布式锁（SETNX + EXPIRE）
- 7.3 Session 共享
- 7.4 接口限流（滑动窗口）

## 第八章 事务与 Lua 脚本

- 8.1 MULTI / EXEC / WATCH —— Redis 事务基础
- 8.2 Redis 事务 ≠ MySQL 事务（不支持回滚）
- 8.3 Lua 脚本 —— 原子性操作的正确姿势

## 第九章 发布/订阅（Pub/Sub）

- 9.1 PUBLISH / SUBSCRIBE 基本用法
- 9.2 适用场景与局限性
- 9.3 与 Stream 的对比

## 第十章 主从复制与高可用

- 10.1 主从复制原理（全量同步 + 增量同步）
- 10.2 哨兵模式（Sentinel）—— 自动故障转移
- 10.3 集群模式（Cluster）—— 数据分片概念
- 10.4 三种部署模式的选择建议

## 第十一章 在项目中使用 Redis

- 11.1 Java —— Spring Boot + Jedis / Lettuce / RedisTemplate
- 11.2 Python —— redis-py 快速上手
- 11.3 Node.js —— ioredis 基本用法
- 11.4 连接池与序列化注意事项

## 第十二章 总结与学习路线

- 12.1 一张图回顾 Redis 全貌（思维导图）
- 12.2 Redis 核心知识点速查表
- 12.3 进阶方向指引：源码阅读、Redis 设计与实现、云服务实践

---

## 附录

- A. 常用命令速查表
- B. redis.conf 关键配置项说明
- C. 推荐学习资源与官方文档链接

---

# 第一章 Redis 是什么

---

## 1.1 一句话理解 Redis

**Redis（Remote Dictionary Server）= 一个运行在内存中的键值数据库。**

你可以把它想象成一个超大的 `HashMap`，数据存在内存里，所以读写速度极快——单机每秒可以处理 **10 万+** 次读写操作。

```
┌─────────────────────────────────────┐
│              Redis                  │
│                                     │
│   Key (字符串)  ──→  Value (多种类型) │
│                                     │
│   "user:1001"  ──→  "张三"           │
│   "order:count"──→  8527            │
│   "rank:game"  ──→  [有序集合]       │
│                                     │
└─────────────────────────────────────┘
```

核心特点一句话总结：

| 特点 | 说明 |
|------|------|
| **基于内存** | 数据主要存储在内存中，读写极快 |
| **键值模型** | 所有数据都是 Key → Value 的映射 |
| **数据类型丰富** | Value 不只是字符串，还支持列表、哈希、集合等 |
| **支持持久化** | 虽然在内存中，但可以把数据保存到磁盘，重启不丢失 |
| **单线程模型** | 命令执行是单线程的，天然避免了并发竞争问题 |

---

## 1.2 Redis 能解决什么问题

Redis 不是万能的，但在以下场景中它是最佳选择：

### 场景一：缓存加速

这是 Redis 最常见的用途。把数据库查询结果缓存到 Redis，下次直接从内存读取，响应时间从几十毫秒降到亚毫秒级。

```
用户请求 → 先查 Redis（命中？直接返回）
                  ↓ 未命中
            查 MySQL → 写入 Redis → 返回
```

### 场景二：会话管理（Session）

Web 应用中，用户登录后的 Session 信息存到 Redis，多个应用服务器可以共享同一份 Session，轻松实现分布式会话。

### 场景三：排行榜

利用 Redis 的有序集合（Sorted Set），天然支持按分数排名，实现游戏排行榜、热搜榜等功能只需要几行命令。

### 场景四：计数器

文章阅读量、点赞数、接口调用次数……Redis 的 `INCR` 命令是原子操作，高并发下也不会出错。

### 场景五：消息队列

利用 List 或 Stream 类型，Redis 可以充当轻量级消息队列，适合对可靠性要求不是极高的异步任务场景。

### 场景六：分布式锁

多个服务需要抢占同一个资源时，Redis 的 `SETNX` 命令可以实现简单高效的分布式锁。

> **一句话概括**：凡是需要 **"高速读写"** 或 **"多服务共享数据"** 的场景，都可以考虑 Redis。

---

## 1.3 Redis vs MySQL —— 什么时候该用 Redis

很多初学者会问：有了 MySQL 为什么还要 Redis？它们不是竞争关系，而是**互补关系**。

| 对比维度 | MySQL | Redis |
|----------|-------|-------|
| 存储位置 | 磁盘 | 内存（可持久化到磁盘） |
| 速度 | 毫秒级 | 微秒 ~ 亚毫秒级 |
| 数据模型 | 关系表（行和列） | 键值对（Key-Value） |
| 数据容量 | 可以存储 TB 级数据 | 受内存大小限制，通常 GB 级 |
| 查询能力 | 支持复杂 SQL 查询 | 只支持按 Key 查找，无 JOIN |
| 事务 | 完整 ACID 事务 | 简单事务，不支持回滚 |
| 典型角色 | 主数据库，数据持久存储 | 辅助层，加速 & 共享 |

### 选择原则

```
问自己两个问题：

1. 这个数据需要复杂查询（JOIN、GROUP BY）吗？
   → 是：用 MySQL
   → 否：继续看第二个问题

2. 这个数据需要高频读写、或者多服务共享？
   → 是：用 Redis（或 Redis + MySQL 配合）
   → 否：MySQL 就够了
```

**实际项目中最常见的架构**：MySQL 做主存储，Redis 做缓存层，两者配合使用。

```
┌────────┐     ┌────────┐     ┌────────┐
│  客户端  │────→│  Redis  │────→│  MySQL  │
│        │←────│ (缓存层) │←────│ (主存储) │
└────────┘     └────────┘     └────────┘

读请求：客户端 → Redis（命中直接返回）→ 未命中则查 MySQL → 回写 Redis
写请求：客户端 → MySQL（写主库）→ 更新/删除 Redis 缓存
```

---

## 1.4 Redis 的整体架构概览

在深入学习之前，先建立一个对 Redis 内部架构的整体认知。

### 单线程模型

Redis 的命令执行是**单线程**的。你可能会问：单线程怎么能这么快？

原因有三：

1. **纯内存操作**：内存读写本身就是纳秒级的
2. **I/O 多路复用**：用一个线程同时监听成千上万个连接（epoll / kqueue）
3. **避免上下文切换**：不需要加锁，没有线程切换的开销

```
          多个客户端连接
         ┌──── Client A
         │──── Client B
         │──── Client C
         ↓
  ┌─────────────────┐
  │  I/O 多路复用器   │  ← 一个线程监听所有连接
  │  (epoll/kqueue)  │
  └───────┬─────────┘
          ↓
  ┌─────────────────┐
  │  命令执行（单线程） │  ← 逐个执行命令，无需加锁
  └───────┬─────────┘
          ↓
  ┌─────────────────┐
  │    内存数据存储    │
  └─────────────────┘
```

> **注意**：Redis 6.0 之后引入了多线程 I/O，但仅用于网络数据的读写，命令执行仍然是单线程的。所以说"Redis 是单线程"这个说法在核心逻辑上依然成立。

### 内存 + 持久化

Redis 的数据存在内存中，但提供了两种持久化机制防止数据丢失：

```
┌──────────────┐
│   内存数据     │
│  (主战场)     │
└──────┬───────┘
       │
       ├──→ RDB 快照：定时把内存数据"拍一张照片"保存到磁盘
       │
       └──→ AOF 日志：把每条写命令追加记录到日志文件
```

这两种机制会在后续章节详细展开，现在只需要知道：**Redis 虽然是内存数据库，但数据是可以持久化的，不会因为重启就全部丢失。**

### Redis 完整架构一图流

```
┌─────────────────────────────────────────────────────┐
│                    Redis Server                      │
│                                                     │
│  ┌──────────┐   ┌──────────────┐   ┌─────────────┐ │
│  │ 网络层    │   │  命令处理器    │   │  数据存储    │ │
│  │ I/O多路复用│──→│  单线程执行   │──→│  内存数据库  │ │
│  └──────────┘   └──────────────┘   └──────┬──────┘ │
│                                           │        │
│                                    ┌──────┴──────┐ │
│                                    │   持久化     │ │
│                                    │  RDB / AOF  │ │
│                                    └─────────────┘ │
│                                                     │
│  ┌──────────┐   ┌──────────┐   ┌────────────────┐  │
│  │ 事务      │   │ Lua脚本   │   │ 发布/订阅      │  │
│  └──────────┘   └──────────┘   └────────────────┘  │
│                                                     │
│  ┌──────────┐   ┌──────────┐   ┌────────────────┐  │
│  │ 主从复制  │   │ 哨兵模式   │   │ 集群模式       │  │
│  └──────────┘   └──────────┘   └────────────────┘  │
└─────────────────────────────────────────────────────┘
```

---

## 本章小结

| 知识点 | 要点 |
|--------|------|
| Redis 本质 | 基于内存的键值数据库，读写极快 |
| 核心场景 | 缓存、会话、排行榜、计数器、消息队列、分布式锁 |
| 与 MySQL 的关系 | 互补而非替代，通常 MySQL 做主存储 + Redis 做缓存 |
| 单线程为什么快 | 纯内存 + I/O 多路复用 + 无锁无切换 |
| 数据安全 | 支持 RDB 快照和 AOF 日志两种持久化方式 |

> **下一章预告**：动手把 Redis 跑起来——安装、启动、用 redis-cli 执行你的第一条命令。

---

# 第二章 快速安装与启动

---

## 2.1 Linux / macOS 安装（源码编译与包管理器）

### 概念

在 Linux 和 macOS 上，Redis 是**一等公民**：官方长期维护，安装方式成熟。你可以用**包管理器**快速安装（适合学习与日常开发），也可以用**源码编译**获得指定版本或自定义编译选项。

```
┌─────────────────────────────────────────────┐
│           你的开发机（Linux / macOS）          │
│                                             │
│   方式 A：apt / yum / brew  →  系统服务      │
│   方式 B：源码 make install →  自定义路径    │
│                                             │
│              都指向同一个 redis-server       │
└─────────────────────────────────────────────┘
```

### 操作

#### Ubuntu / Debian（apt）

```bash
sudo apt update
sudo apt install redis-server -y
sudo systemctl enable redis-server
sudo systemctl start redis-server
sudo systemctl status redis-server
```

#### CentOS / RHEL（yum / dnf）

CentOS 7 及类似发行版常用 `yum`，较新版本用 `dnf`：

```bash
# CentOS 7 示例（需 EPEL 源时先安装 epel-release）
sudo yum install epel-release -y
sudo yum install redis -y
sudo systemctl enable redis
sudo systemctl start redis
sudo systemctl status redis
```

```bash
# Fedora / 新版 RHEL 等（dnf）
sudo dnf install redis -y
sudo systemctl enable redis
sudo systemctl start redis
```

#### macOS（Homebrew）

```bash
brew install redis
brew services start redis   # 开机自启 + 后台运行
# 或仅当前会话前台运行：redis-server /opt/homebrew/etc/redis.conf
```

#### 源码编译（通用思路）

适合需要**固定主版本**或学习编译流程时使用。

**操作步骤概要**：

1. 安装编译依赖（如 `gcc`、`make`；Debian 系可装 `build-essential`）。
2. 下载源码包、解压、进入目录。
3. 执行 `make`，再 `sudo make install`（或指定 `PREFIX`）。

**示例**（版本号请到 [https://redis.io/download](https://redis.io/download) 核对最新稳定版）：

```bash
cd /tmp
wget https://download.redis.io/redis-stable.tar.gz
tar xzf redis-stable.tar.gz
cd redis-stable
make
sudo make install    # 默认可把 redis-server、redis-cli 装到 /usr/local/bin
```

编译完成后，可用 `redis-server` 启动（可配合自定义 `redis.conf`）。

### 示例：确认服务已监听

```bash
redis-cli PING
# 期望输出：PONG
```

若包管理器安装的 Redis 未自动监听本机，请检查配置文件中的 `bind` 与 `protected-mode`，并确认防火墙未阻断默认端口 **6379**。

---

## 2.2 Windows 安装（WSL / Docker）

### 概念

**Redis 官方不提供 Windows 原生服务端支持**（不再有官方 Windows 版安装包）。在 Windows 上学习或开发，推荐两条路：

```
┌──────────────────────────────────────────────┐
│                  Windows 电脑                 │
│                                              │
│   路径 1：WSL2（Linux 子系统）→ 按 2.1 安装    │
│   路径 2：Docker Desktop → Linux 容器跑 Redis │
│                                              │
│   两者都是在「Linux 环境」里跑官方 Redis       │
└──────────────────────────────────────────────┘
```

### 操作：WSL2 安装 Redis

1. 在微软文档中启用 **WSL2**，并安装一个 Linux 发行版（如 Ubuntu）。
2. 打开 **WSL 终端**，按 **2.1 节** Ubuntu 的方式安装 `redis-server`。
3. 在 Windows 上用 `redis-cli` 连接时，主机名填 **WSL 的 IP** 或 **localhost**（视 WSL 网络版本与端口转发而定）；若连不上，可在 WSL 内先用 `redis-cli` 验证服务正常。

**示例**（在 WSL 内）：

```bash
sudo apt update && sudo apt install redis-server -y
sudo service redis-server start
redis-cli PING
```

### 操作：Docker Desktop

1. 安装 [Docker Desktop for Windows](https://www.docker.com/products/docker-desktop/) 并确保已启动。
2. 使用 **2.3 节** 的 `docker run` 命令一键启动 Redis（推荐）。

这样无需在 WSL 里单独维护 `redis-server` 系统服务，版本切换也更方便。

---

## 2.3 Docker 一键启动（推荐）

### 概念

Docker 在本地起一个 **Linux 容器**，里面跑官方 **redis** 镜像。你只要映射端口、（可选）挂载数据卷，就能在几分钟内得到与生产环境接近的运行方式。

```
  你的电脑                    Docker 容器
┌─────────────┐            ┌─────────────────┐
│ redis-cli   │──6379──────│  redis-server   │
│ 或应用代码   │            │  (redis:7-alpine)│
└─────────────┘            │  + 数据卷(可选)   │
                             └─────────────────┘
```

### 操作

在已安装 Docker 的机器上执行（**一行**即可跑起来）：

```bash
docker run -d \
  --name my-redis \
  -p 6379:6379 \
  -v redis-data:/data \
  redis:7-alpine \
  redis-server --appendonly yes
```

### 参数说明

| 参数 / 片段 | 含义 |
|-------------|------|
| `-d` | 后台运行容器 |
| `--name my-redis` | 容器名，方便 `docker stop` / `docker start` |
| `-p 6379:6379` | 把宿主机 6379 映射到容器内 6379 |
| `-v redis-data:/data` | 命名卷持久化数据（镜像默认数据目录常为 `/data`） |
| `redis:7-alpine` | 官方镜像，7.x + Alpine 体积小 |
| `redis-server --appendonly yes` | 容器启动命令：开启 AOF，重启少丢数据 |

### 示例：进入 redis-cli

```bash
docker exec -it my-redis redis-cli
```

在提示符下输入 `PING`，应得到 `PONG`。输入 `exit` 退出客户端（容器仍在运行）。

**常用维护命令**：

```bash
docker ps                    # 查看运行中的容器
docker stop my-redis         # 停止
docker start my-redis        # 再次启动
docker logs my-redis         # 查看日志
```

---

## 2.4 连接 Redis：redis-cli 基本操作

### 概念

**redis-cli** 是官方命令行客户端。连上服务器后，你发送的是 **Redis 命令**（文本协议），服务器返回结果。先掌握几条命令，就能验证安装并理解「键值存储」。

```
  redis-cli                Redis Server
     │                          │
     │  PING / SET / GET ...    │
     ├─────────────────────────→│
     │←─────────────────────────┤
     │  PONG / OK / value ...    │
```

### 操作

| 命令 | 作用 |
|------|------|
| `PING` | 健康检查，正常返回 `PONG` |
| `SET key value` | 设置字符串键值 |
| `GET key` | 读取键对应的值 |
| `DEL key [key ...]` | 删除一个或多个键 |
| `KEYS pattern` | 按模式列出键名（**生产慎用**，见下） |

连接方式：

- 本机默认：`redis-cli`
- 指定主机与端口：`redis-cli -h 127.0.0.1 -p 6379`
- 有密码时：`redis-cli -a yourpassword`（注意脚本与历史记录泄露风险，生产建议用环境变量或配置文件）

### 示例：完整终端交互

```text
$ redis-cli
127.0.0.1:6379> PING
PONG
127.0.0.1:6379> SET tutorial:chapter "2"
OK
127.0.0.1:6379> GET tutorial:chapter
"2"
127.0.0.1:6379> SET tutorial:author "beginner"
OK
127.0.0.1:6379> KEYS tutorial:*
1) "tutorial:chapter"
2) "tutorial:author"
127.0.0.1:6379> DEL tutorial:author
(integer) 1
127.0.0.1:6379> GET tutorial:author
(nil)
127.0.0.1:6379> exit
```

### 重要提醒：`KEYS` 与 `SCAN`

- **`KEYS *`**（或任意模式）会**遍历整个键空间**，键很多时会**阻塞 Redis**，影响所有客户端。
- **学习、本地空库**用 `KEYS` 没问题；**生产环境**应使用 **`SCAN`** 命令渐进式迭代键，避免长时间阻塞。

后续章节会单独演示 `SCAN` 的用法；现在你只要记住：**不要在生产对大库执行 `KEYS *`。**

---

## 2.5 可视化工具推荐（RedisInsight / Another Redis Desktop Manager）

### 概念

图形化工具适合：**浏览键、查看内存与统计、执行命令、分析慢查询**。它们连的还是同一个 Redis 协议（默认 **6379**），只是多了一个「桌面或 Web 界面」。

```
┌──────────────┐     TCP/6379      ┌──────────────┐
│ RedisInsight │ ────────────────→ │ Redis Server │
│ 或 ARDM 等    │                   │              │
└──────────────┘                   └──────────────┘
```

### 操作与配置要点

#### RedisInsight（官方）

- **定位**：Redis 官方出品的可视化管理与监控工具（有桌面版与一定部署方式，以官网说明为准）。
- **连接配置**：Host 填 `127.0.0.1`（本机）或服务器 IP；Port **6379**；若启用 ACL/密码，在连接表单中填写用户名、密码。
- **适用**：希望与官方生态一致、需要监控与多实例管理的场景。

官网：[https://redis.io/insight/](https://redis.io/insight/)

#### Another Redis Desktop Manager（ARDM）

- **定位**：开源跨平台桌面客户端，轻量连接、浏览键、执行命令。
- **连接配置**：同样填写 **主机 + 6379 + 密码（如有）**；Docker 或 WSL 时注意「能访问到 Redis 的那张网卡」的 IP。
- **适用**：快速看键值、本地开发调试。

> 小提示：无论用哪种 GUI，**底层命令与权限与 redis-cli 一致**；不要在生产环境把无密码的 Redis 暴露在公网。

---

## 本章小结

| 知识点 | 要点 |
|--------|------|
| Linux / macOS | apt / yum(dnf) / brew 快速安装；源码适合固定版本与定制 |
| Windows | 无官方原生服务端；用 **WSL2** 或 **Docker** 跑 Linux 版 Redis |
| Docker 推荐 | `docker run -d --name -p -v redis:7-alpine`；`docker exec -it … redis-cli` 进入命令行 |
| redis-cli 入门 | `PING` / `SET` / `GET` / `DEL`；`KEYS` 仅适合本地学习，生产用 `SCAN` |
| 可视化 | RedisInsight（官方）、Another Redis Desktop Manager 等；连接 **主机:6379** + 认证信息 |

> **下一章预告**：系统学习 Redis 的**数据类型**（字符串、列表、哈希、集合、有序集合）——用对的结构解决问题，而不仅是 `SET` / `GET`。

---

# 第三章 五大基础数据类型

Redis 是 **键值型** 数据库：每个键（key）对应一个值（value）。值的「形态」由 **数据类型** 决定。掌握五种基础类型，就等于掌握了 Redis 日常开发的半壁江山。

本章用一个贯穿场景 **「星选商城」**（电商 + 轻社交）来串联讲解：用户、商品、订单、动态、标签、排行榜都落在 Redis 里，你可以边读边在 `redis-cli` 里敲命令。

```
                    ┌─────────────┐
         key        │   value     │  ← 类型决定 value 怎么存、怎么用
    "user:1001" ──► │  (String)   │
    "cart:1001" ──► │  (Hash)     │
    "feed:home" ──► │  (List)     │
    "tag:数码"    ──► │  (Set)      │
    "hot:sales"   ──► │  (ZSet)     │
                    └─────────────┘
```

**阅读约定**：下文示例默认你已连接本机 Redis（`redis-cli`），且未设置密码。若 key 已存在，可先 `DEL key` 再重做演示。

---

## 3.1 String（字符串）

### 是什么

String 是最简单的类型：**一个 key 对应一段二进制安全字符串**（最大约 512MB）。可以存文本、数字字符串、序列化后的 JSON、甚至图片二进制（一般不推荐大对象）。

```
  key              value (String)
  ─────────────────────────────
  product:2001     "{\"name\":\"耳机\"}"
  views:2001       "12840"
```

### 常用命令（redis-cli 示例）

| 命令 | 作用 |
|------|------|
| `SET` / `GET` | 设置、读取单个字符串 |
| `MSET` / `MGET` | 一次设置、读取多个 key |
| `INCR` / `DECR` | 将数字字符串原子自增、自减 |
| `EXPIRE` | 给已有 key 设置过期秒数 |
| `SET key value EX seconds` | 写入同时设过期（常用） |
| `SETNX` | 仅当 key 不存在时才设置（常用于锁） |

**基础读写**

```text
127.0.0.1:6379> SET product:2001:detail "{\"id\":2001,\"name\":\"降噪耳机\",\"price\":899}"
OK
127.0.0.1:6379> GET product:2001:detail
"{\"id\":2001,\"name\":\"降噪耳机\",\"price\":899}"

127.0.0.1:6379> MSET cache:page:home "<html>...</html>" cache:page:about "<html>...</html>"
OK
127.0.0.1:6379> MGET cache:page:home cache:page:about
1) "<html>...</html>"
2) "<html>...</html>"
```

**计数器（原子操作，并发安全）**

```text
127.0.0.1:6379> SET views:2001 100
OK
127.0.0.1:6379> INCR views:2001
(integer) 101
127.0.0.1:6379> INCRBY views:2001 9
(integer) 110
127.0.0.1:6379> DECR views:2001
(integer) 109
```

**过期与缓存**

```text
127.0.0.1:6379> SET session:user:1001 "token-abc" EX 3600
OK
127.0.0.1:6379> TTL session:user:1001
(integer) 3598

127.0.0.1:6379> SET promo:banner "618大促" EX 86400
OK
127.0.0.1:6379> EXPIRE promo:banner 7200
(integer) 1
127.0.0.1:6379> TTL promo:banner
(integer) 7199
```

**SETNX 与简单分布式锁思路**

```text
127.0.0.1:6379> DEL lock:pay:order:9001
(integer) 1
127.0.0.1:6379> SETNX lock:pay:order:9001 "instance-A"
(integer) 1
127.0.0.1:6379> SETNX lock:pay:order:9001 "instance-B"
(integer) 0
```

第二个客户端拿不到锁（返回 0）。生产环境需配合 **唯一值 + Lua/原子释放 + 过期时间**（如 `SET key value NX EX`），这里仅演示概念。

### 典型场景（星选商城）

- **缓存**：商品详情 JSON、首页 HTML 片段，配合 `EX` 控制失效时间。
- **计数器**：商品浏览量 `views:商品ID`、接口限流计数等，用 `INCR`/`INCRBY`。
- **分布式锁**：订单支付、库存扣减等互斥操作，用 `SETNX` 或 `SET ... NX EX` 作为锁的占位（需完善释放与续期逻辑）。

---

## 3.2 Hash（哈希）

### 是什么

Hash 是一个 **字段（field）→ 值（value）** 的映射表，**适合表示一个「对象」**，且可以只读写部分字段，不必像 String 那样整段 JSON 来回传。

```
  key: user:1001
  ┌────────────┬──────────────┐
  │ field      │ value        │
  ├────────────┼──────────────┤
  │ name       │ 小林         │
  │ level      │ 5            │
  │ city       │ 上海         │
  └────────────┴──────────────┘
```

### 常用命令（redis-cli 示例）

| 命令 | 作用 |
|------|------|
| `HSET` / `HGET` | 设置、获取单个字段 |
| `HMSET` | 一次设置多个字段（Redis 4.0+ 也可用多条 `HSET`） |
| `HGETALL` / `HKEYS` / `HVALS` | 取全部或键、值列表 |
| `HDEL` | 删除字段 |
| `HEXISTS` | 判断字段是否存在 |
| `HLEN` | 字段个数 |

**存用户资料（对象）**

```text
127.0.0.1:6379> HSET user:1001 name "小林" level 5 city "上海"
(integer) 3
127.0.0.1:6379> HGET user:1001 name
"小林"
127.0.0.1:6379> HGET user:1001 level
"5"

127.0.0.1:6379> HMSET product:2001 name "降噪耳机" price "899" stock "120"
OK
127.0.0.1:6379> HGETALL product:2001
1) "name"
2) "降噪耳机"
3) "price"
4) "899"
5) "stock"
6) "120"
```

**删除与存在性**

```text
127.0.0.1:6379> HEXISTS user:1001 city
(integer) 1
127.0.0.1:6379> HDEL user:1001 city
(integer) 1
127.0.0.1:6379> HEXISTS user:1001 city
(integer) 0
127.0.0.1:6379> HLEN user:1001
(integer) 2
```

### 典型场景（星选商城）

- **用户信息**：`user:用户ID`，字段如昵称、等级、默认地址 ID。
- **商品详情字段**：`product:商品ID`，名称、价、库存等；改库存只 `HSET product:2001 stock 119`，不必重写整段 String。
- **购物车一行**：也可用 Hash，`cart:用户ID` 里 `field=商品ID`，`value=数量`（与 String 存整份 JSON 相比，更新单品数量更省带宽）。

---

## 3.3 List（列表）

### 是什么

List 是 **双向链表**（逻辑上是有序的字符串列表），可从两头压入、弹出，支持按索引范围读取。适合 **FIFO 队列** 或 **最新 N 条** 时间线。

```
  key: feed:user:1001
  链表头部 ◄── LPUSH ── 新动态
      │
      ▼
   [ A , B , C , D ]  ──► LRANGE 0 9 取最新 10 条
      │
      ▼
  链表尾部 ◄── RPUSH
```

### 常用命令（redis-cli 示例）

| 命令 | 作用 |
|------|------|
| `LPUSH` / `RPUSH` | 从左侧或右侧插入元素 |
| `LPOP` / `RPOP` | 从左侧或右侧弹出 |
| `LRANGE` | 按索引范围查看（闭区间） |
| `LLEN` | 列表长度 |
| `BRPOP` / `BLPOP` | 阻塞式弹出，可做简单队列消费者 |

**发动态、看时间线**

```text
127.0.0.1:6379> DEL feed:user:1001
(integer) 1
127.0.0.1:6379> LPUSH feed:user:1001 "post:501" "post:502" "post:503"
(integer) 3
127.0.0.1:6379> LRANGE feed:user:1001 0 -1
1) "post:503"
2) "post:502"
3) "post:501"
127.0.0.1:6379> LLEN feed:user:1001
(integer) 3
```

**简单消息队列（生产者 / 消费者）**

```text
127.0.0.1:6379> DEL mq:order:notify
(integer) 1
127.0.0.1:6379> RPUSH mq:order:notify "order:9001:paid" "order:9002:paid"
(integer) 2
127.0.0.1:6379> LPOP mq:order:notify
"order:9001:paid"
127.0.0.1:6379> LPOP mq:order:notify
"order:9002:paid"
```

**阻塞消费（另开一个终端演示更直观）**

终端 A：

```text
127.0.0.1:6379> BRPOP mq:order:notify 0
```

终端 B 推入一条后，A 会收到类似：

```text
1) "mq:order:notify"
2) "order:9003:paid"
```

`0` 表示一直阻塞直到有数据（秒数可改为超时时间）。

### 典型场景（星选商城）

- **消息队列**：订单支付成功后的异步通知、发券、日志推送（轻量场景；高可靠需 Kafka 等）。
- **最新动态**：用户主页 `feed:user:ID`，`LPUSH` + `LTRIM 0 199` 可只保留最近 200 条 ID。

---

## 3.4 Set（集合）

### 是什么

Set 是 **无序、不重复** 的字符串集合。交集、并集、差集运算原生支持，适合 **标签、好友、去重**。

```
  tag:数码 = { phone, audio, laptop }
  tag:音频 = { audio, speaker }

  SINTER → { audio }     共同标签
  SUNION → { phone, audio, laptop, speaker }
```

### 常用命令（redis-cli 示例）

| 命令 | 作用 |
|------|------|
| `SADD` | 添加成员（自动去重） |
| `SMEMBERS` | 列出所有成员 |
| `SISMEMBER` | 判断是否成员 |
| `SINTER` / `SUNION` / `SDIFF` | 交、并、差 |
| `SCARD` | 集合大小 |

**商品标签**

```text
127.0.0.1:6379> SADD tag:数码 phone audio laptop
(integer) 3
127.0.0.1:6379> SADD tag:音频 audio speaker
(integer) 2
127.0.0.1:6379> SMEMBERS tag:数码
1) "phone"
2) "laptop"
3) "audio"
127.0.0.1:6379> SISMEMBER tag:数码 audio
(integer) 1
```

**共同兴趣 / 共同好友（交集）**

```text
127.0.0.1:6379> SADD user:1001:follows 2002 2003 2005
(integer) 3
127.0.0.1:6379> SADD user:1002:follows 2003 2005 2008
(integer) 3
127.0.0.1:6379> SINTER user:1001:follows user:1002:follows
1) "2003"
2) "2005"
127.0.0.1:6379> SUNION user:1001:follows user:1002:follows
1) "2002"
2) "2003"
3) "2005"
4) "2008"
127.0.0.1:6379> SDIFF user:1001:follows user:1002:follows
1) "2002"
127.0.0.1:6379> SCARD user:1001:follows
(integer) 3
```

### 典型场景（星选商城）

- **标签系统**：`tag:类目名` 或反向 `product:2001:tags` 用 Set 存标签集合。
- **共同关注**：两个用户关注 Set 做 `SINTER`。
- **去重**：如「今日已领取优惠券的用户 ID」用 `SADD coupons:daily:618 userId`，`SISMEMBER` 判断是否领过。

---

## 3.5 Sorted Set（有序集合，ZSet）

### 是什么

ZSet 与 Set 一样 **成员不重复**，但每个成员带一个 **分数（score，双精度浮点）**。Redis 按 score **排序**，可 **按排名或按分数范围** 取数据。适合 **排行榜、延时任务（按时间戳当 score）**。

```
  key: hot:sales:week
  member    score(销量)
  ─────────────────────
  2001      9800
  2003      8750
  2002      1200

  按 score 从大到小 → 热销榜
```

### 常用命令（redis-cli 示例）

| 命令 | 作用 |
|------|------|
| `ZADD` | 添加或更新成员分数 |
| `ZRANGE` / `ZREVRANGE` | 按排名升序 / 降序取（可 `WITHSCORES`） |
| `ZRANK` / `ZREVRANK` | 成员名次（从 0 开始） |
| `ZSCORE` | 查某成员分数 |
| `ZRANGEBYSCORE` | 按分数区间取成员 |

**周销量榜**

```text
127.0.0.1:6379> ZADD hot:sales:week 1200 product:2001 8750 product:2002 9800 product:2003
(integer) 3
127.0.0.1:6379> ZREVRANGE hot:sales:week 0 2 WITHSCORES
1) "product:2003"
2) "9800"
3) "product:2002"
4) "8750"
5) "product:2001"
6) "1200"

127.0.0.1:6379> ZRANK hot:sales:week product:2002
(integer) 1
127.0.0.1:6379> ZREVRANK hot:sales:week product:2002
(integer) 1
127.0.0.1:6379> ZSCORE hot:sales:week product:2002
"8750"
```

**按分数区间（如延迟队列：score = 到期时间戳）**

```text
127.0.0.1:6379> ZADD delay:task 1710000000 "refund:9001" 1710003600 "sms:remind"
(integer) 2
127.0.0.1:6379> ZRANGEBYSCORE delay:task 0 1710000000 WITHSCORES
1) "refund:9001"
2) "1710000000"
```

实际应用中会用「当前时间」作为查询上界，配合 `ZPOPMIN` 等（进阶）做调度。

### 典型场景（星选商城）

- **排行榜**：小时榜、周榜、类目榜，member 用 `product:ID` 或 `user:ID`，score 用销量、积分、热度。
- **延迟队列**：score 存执行时间，`ZRANGEBYSCORE` 拉到期任务（需与消费逻辑配合，避免重复执行）。

---

## 本章小结

| 类型 | 值长什么样 | 核心直觉 | 星选商城中的例子 |
|------|------------|----------|------------------|
| **String** | 一段字符串 / 数字串 | 整块读写，支持过期与原子加减 | 商品详情 JSON 缓存、浏览量、锁占位 |
| **Hash** | 字段 → 小值 | 一个对象，按字段更新 | `user:ID`、`product:ID` 多字段 |
| **List** | 有序链表 | 队列、时间线、两端操作 | 订单通知队列、用户动态 ID 列表 |
| **Set** | 无序不重复集合 | 成员运算、去重 | 标签、共同关注、领券去重 |
| **ZSet** | 不重复成员 + 分数排序 | 排名与区间 | 热销榜、按时间调度的延迟任务 |

**选型口诀**：单值缓存用 **String**；对象多字段用 **Hash**；排队或时间线用 **List**；只要唯一与集合运算用 **Set**；要排序或排名用 **ZSet**。

---

## 下一章预告

第四章将离开「单个 key 怎么存」，进入 **键空间与实用技巧**：通配与扫描（`KEYS` 与 `SCAN`）、过期策略与内存淘汰、管道与事务初体验，以及如何在真实项目中 **设计 key 命名规范** 与避免常见坑。掌握这些，你的 Redis 使用会从「会敲命令」进阶到「能稳态上线」。

---

# 第四章 三个进阶数据类型（了解即可）

> **本章定位**：Bitmap、HyperLogLog、Stream 属于「锦上添花」的能力。初学阶段知道它们**解决什么问题**、**大概怎么用**即可；真上生产前再查官方文档细抠参数与边界情况。

---

## 4.1 Bitmap —— 签到统计、布隆过滤器基础

### 是什么

Bitmap（位图）不是一种新的「独立类型名」，而是把 **String 的值当成一串二进制位** 来用：每个 bit 只能是 0 或 1，适合表示「有 / 无」「是 / 否」这类极省空间的标记。

```
内存里可以想象成一长串开关（每个用户、每一天占 1 bit）：

  bit 位置:  0  1  2  3  4  5  ...
            |--|--|--|--|--|--|...
  含义示例:  签 签 未 签 签 未 ...
```

**特点简述**：

| 优点 | 说明 |
|------|------|
| 省空间 | 大量布尔标记时，比存很多独立 key 更紧凑 |
| 运算快 | 可按位设置、统计、做 AND/OR 等位运算 |

**与布隆过滤器**：布隆过滤器常用「多个哈希 → 多个 bit 位置」的思路；Redis 里可用 Bitmap **模拟简单布隆或配合业务自己做标记**，完整布隆可再了解 RedisBloom 等模块（本章不展开）。

### 核心命令

| 命令 | 作用 |
|------|------|
| `SETBIT key offset value` | 将 `key` 在偏移 `offset` 上的 bit 设为 0 或 1 |
| `GETBIT key offset` | 读取指定偏移上的 bit |
| `BITCOUNT key [start end]` | 统计值为 1 的 bit 个数（可限定字节范围） |
| `BITOP operation destkey key [key...]` | 对多个 key 做 AND / OR / XOR / NOT，结果写入 `destkey` |

### 典型场景：用户连续签到统计

**思路**：按「用户 + 某段时间」用一条位图表示每一天是否签到；`offset` 可用「一年中的第几天」等规则映射。

```text
# 用户 user:1001 在 2025 年的签到位图（示意：第 1 天签到了）
SETBIT sign:user:1001:2025 0 1
GETBIT sign:user:1001:2025 0
# (integer) 1

# 再签几天（第 2、3 天）
SETBIT sign:user:1001:2025 1 1
SETBIT sign:user:1001:2025 2 1

# 统计这一年（或某段字节范围）一共签了多少天
BITCOUNT sign:user:1001:2025
```

**连续签到**：可在应用里配合 `GETBIT` 从某天往前扫，或把「连续天数」另外缓存；复杂规则仍以业务代码为主，Bitmap 负责**高密度存 yes/no**。

---

## 4.2 HyperLogLog —— 海量数据基数统计

### 是什么

**基数（cardinality）**：集合里**不重复元素的个数**。例如很多用户 ID 访问过页面，你想知道「大约有多少个不同用户」，而不是把每个 ID 都存下来。

HyperLogLog（HLL）是一种**概率型数据结构**：用固定很小的内存估算「去重后的数量」，**结果有误差**（通常可接受），**不能列出具体是哪些元素**。

```
精确集合:  { A, B, C, A, B }  -->  基数 = 3（要存全量或去重结构）
HyperLogLog: 只接收元素流 -->  输出 ≈ 3（只占几 KB 级内存，有误差）
```

**适用边界**：要的是「大概多少」且数据量巨大；要**100% 准确**或要**枚举所有不同值**，请用 Set 等其他结构。

### 核心命令

| 命令 | 作用 |
|------|------|
| `PFADD key element [element ...]` | 向 HyperLogLog 增加元素（可多个） |
| `PFCOUNT key [key ...]` | 返回估算基数；多个 key 时返回合并后的估算 |
| `PFMERGE destkey sourcekey [sourcekey ...]` | 合并多个 HLL 到 `destkey` |

### 典型场景：UV（独立访客）统计

**思路**：每个页面或全站一个 HLL key，每次访问把用户标识 `PFADD` 进去，用 `PFCOUNT` 看近似 UV。

```text
# 今日首页 UV
PFADD uv:home:20250324 user_1001 user_1002 user_1001
PFCOUNT uv:home:20250324
# 返回类似 (integer) 2  （重复 user_1001 只算一次，结果为估算值）

# 多源合并（例如把多个子页面的 UV 合成「板块 UV」）
PFADD uv:sectionA:20250324 u1 u2
PFADD uv:sectionB:20250324 u2 u3
PFMERGE uv:board:20250324 uv:sectionA:20250324 uv:sectionB:20250324
PFCOUNT uv:board:20250324
```

---

## 4.3 Stream —— Redis 原生消息队列（Redis 5.0+）

### 是什么

**Stream** 是 Redis 5.0 起提供的**日志型、可持久感知**的结构：消息带 **ID（时间有序）**，支持**消费者组**（同一条消息可被组内一个消费者认领），适合当**轻量级消息队列**或**事件流**。

```
生产者                         Stream (按 ID 追加)
   |                                |
   +--- XADD ----------------------> [ ID-1 msg1, ID-2 msg2, ... ]
                                         |
消费者组 / XREAD <-----------------------+
```

**前提**：使用 Stream 前确认 Redis 版本 **≥ 5.0**（更完善的组特性在后续版本持续演进）。

### 核心命令（入门够用版）

| 命令 | 作用 |
|------|------|
| `XADD key ID field value [field value ...]` | 向流追加一条消息；`ID` 常用 `*` 由 Redis 自动生成 |
| `XREAD [COUNT n] [BLOCK ms] STREAMS key ID` | 按 ID 读取；`BLOCK` 可阻塞等待新消息 |
| `XRANGE key start end [COUNT n]` | 按 ID 范围遍历历史消息 |
| `XGROUP CREATE key groupname id` | 创建消费者组；`id` 常用 `0` 或 `$` |
| `XREADGROUP GROUP group consumer COUNT n STREAMS key >` | 组内消费者拉取**未投递给自己组内其他消费者**的新消息（`>` 表示新消息） |

### 典型场景：轻量级消息队列

```text
# 1) 生产：往订单事件流里写一条
XADD orders * type paid order_id 10001 user_id 200
# 返回类似 "1740000000000-0" 的消息 ID

# 2) 简单消费：从开头读两条（非组模式，入门演示）
XRANGE orders - + COUNT 2

# 3) 阻塞读新消息（0 表示只读新产生的；BLOCK 5000 最多等 5 秒）
XREAD BLOCK 5000 STREAMS orders $

# 4) 消费者组（需先建组，再从组里读）
XGROUP CREATE orders cg1 0 MKSTREAM
XREADGROUP GROUP cg1 worker1 COUNT 10 BLOCK 2000 STREAMS orders >
```

**与 List 做队列的对比**：

| 对比项 | List（LPUSH + BRPOP 等） | Stream |
|--------|--------------------------|--------|
| 消息标识 | 无统一内置 ID（靠值自己约定） | 内置时间有序 ID |
| 消费语义 | 弹出即「拿走」，需自己 ack 方案 | 原生消费者组、pending、ack（`XACK` 等） |
| 历史与追溯 | 弹出后默认难追溯 | 可保留日志、按范围查 |
| 复杂度 | 模型简单，够用很多场景 | 概念与命令更多，适合要明确「流 + 组」的场景 |

**小结一句**：只要「队列入队出队、简单任务」List 往往够用；要 **ID、多消费者协作、可回溯** 时再考虑 Stream。

---

## 本章小结

| 类型 | 一句话 | 核心命令印象 | 典型场景 |
|------|--------|--------------|----------|
| Bitmap | String 当位数组，极省空间存 0/1 | `SETBIT` / `GETBIT` / `BITCOUNT` / `BITOP` | 签到、日活标记、简单位运算统计 |
| HyperLogLog | 极小内存估算「去重个数」，有误差 | `PFADD` / `PFCOUNT` / `PFMERGE` | UV、海量基数估算 |
| Stream | 带 ID 的消息流 + 消费者组 | `XADD` / `XREAD` / `XRANGE` / `XGROUP` + `XREADGROUP` | 轻量队列、事件流 |

---

## 下一章预告

**第五章** 将回到日常开发中最常用的「组合拳」：键的过期与内存策略、简单事务与乐观锁思路、以及如何用 Redis 做缓存时避免典型坑（穿透、击穿、雪崩等概念入门）。我们会用短示例把「怎么用」和「要注意什么」对齐，方便你直接对照自己的项目思考。

---

# 第五章 Key 管理与过期策略

本章围绕三个问题：**Key 怎么命名和管理**、**过期后 Redis 怎么删**、**内存满了怎么办**。掌握这三点，日常开发与排障会轻松很多。

---

## 5.1 Key 的命名规范

### 推荐格式：`业务:对象:id`

把「谁、什么、哪一条」写进名字里，便于阅读、排查和按前缀批量扫描。

```
推荐示意：

  user:1001:name     用户 1001 的姓名
  user:1001:profile  用户 1001 的资料
  order:20240324001:items   订单下的明细（可再细分）
```

| 组成部分 | 含义 | 示例 |
|---------|------|------|
| 业务域 | 模块或业务线 | `user`、`order`、`cache` |
| 对象类型 | 存的实体 | `session`、`cart` |
| 标识 | 主键或业务单号 | `1001`、`20240324001` |
| 字段（可选） | 具体属性或子集合 | `name`、`items` |

### 好的命名 vs 坏的命名

| 类型 | 示例 | 说明 |
|------|------|------|
| 好 | `user:1001:name` | 一眼能看出业务、实体、id、字段 |
| 好 | `cache:product:sku:88392` | 前缀统一，方便 `SCAN user:*` 等模式 |
| 坏 | `a`、`x1`、`data` | 无业务语义，难以维护 |
| 坏 | `user1001name` | 无分隔，id 与字段粘连，易误读 |
| 坏 | 过长且无结构 | 浪费内存，命令行里也难读 |

**小建议：**

- 统一使用小写和固定分隔符（常见为 `:`），团队内写一份简短约定即可。
- 避免在 Key 里塞特别长的动态字符串；特别长的标识可哈希缩短后再拼进名字。

---

## 5.2 常用 Key 操作命令

下面命令均在 `redis-cli` 中演示。请先能连上本机 Redis（默认 `127.0.0.1:6379`）。

### 设置与过期相关

```text
127.0.0.1:6379> SET user:1001:name "Alice"
OK
127.0.0.1:6379> EXPIRE user:1001:name 60
(integer) 1
127.0.0.1:6379> TTL user:1001:name
(integer) 58
```

| 命令 | 作用 |
|------|------|
| `EXPIRE key seconds` | 为已有 key 设置秒级过期时间 |
| `PEXPIRE key ms` | 毫秒级过期 |
| `TTL key` | 剩余秒数；-1 表示未设置过期；-2 表示 key 不存在 |
| `PTTL key` | 剩余毫秒数 |
| `PERSIST key` | 去掉过期时间，变为持久 key |

### 存在性、类型、改名、删除

```text
127.0.0.1:6379> EXISTS user:1001:name
(integer) 1
127.0.0.1:6379> TYPE user:1001:name
string
127.0.0.1:6379> RENAME user:1001:name user:1001:display_name
OK
127.0.0.1:6379> DEL user:1001:display_name
(integer) 1
```

| 命令 | 作用 |
|------|------|
| `EXISTS key [key ...]` | 存在返回 1（或多个存在个数），否则 0 |
| `TYPE key` | 返回 `string`、`list`、`hash` 等 |
| `RENAME key newkey` | 改名；`RENAMENX` 仅当 newkey 不存在时成功 |
| `DEL key [key ...]` | 删除一个或多个 key |

### 查找 Key：`KEYS` 与 `SCAN`

```text
127.0.0.1:6379> KEYS user:*
1) "user:1001:name"
```

```text
127.0.0.1:6379> SCAN 0 MATCH user:* COUNT 10
1) "0"
2) 1) "user:1001:name"
```

| 命令 | 适用场景 | 注意 |
|------|----------|------|
| `KEYS pattern` | 仅**小数据量**、本机调试 | 会阻塞，生产慎用 |
| `SCAN cursor [MATCH] [COUNT]` | **生产环境**遍历 | 游标迭代，需多次调用直至游标回到 0 |

**记忆口诀：** 线上查 key 用 `SCAN`，不要用 `KEYS` 扫全库。

---

## 5.3 过期删除策略

过期时间到了以后，key **不会立刻从内存里消失**，Redis 用两种方式配合清理。

### 惰性删除（Lazy expiration）

```
访问 key 时
    |
    v
  已过期? ----是----> 立刻删除，对客户端表现为「没有这个 key」
    |
   否
    |
    v
  正常返回数据
```

- **含义：** 只有**读/写命中**这个 key 时，才检查是否过期，过期则删。
- **优点：** 不占用额外 CPU 去扫全库。
- **缺点：** 若 key 一直没人访问，可能长期占内存（直到被定期删除或淘汰策略处理）。

### 定期删除（Active expiration）

```
定时任务（抽样）
    |
    v
  随机抽一批 key 检查过期
    |
    v
  过期的删掉，未过期则放过
```

- **含义：** Redis **周期性地**随机抽查一部分 key，删掉其中已过期的。
- **优点：** 能慢慢「消化」那些不再被访问的过期 key。
- **缺点：** 单次抽查有限，**不能保证**某一时刻所有过期 key 都已删除。

### 两种策略为什么要配合？

```
        惰性删除              定期删除
    （访问时清理）          （后台抽样清理）
            \                    /
             \                  /
              v                v
           「尽快对用户一致」  「慢慢回收冷数据内存」
```

- **惰性删除**保证：你**用到**的 key 一定是「未过期或已被当作不存在」的，语义正确。
- **定期删除**减轻：大量过期但**永不访问**的 key 长期占内存的问题。
- 二者结合：在**CPU 开销**与**内存回收**之间取得平衡；若仍内存紧张，还需依赖下一节的 **maxmemory 淘汰策略**。

---

## 5.4 内存淘汰策略（maxmemory-policy）

当 Redis 配置了 **`maxmemory`**（最大使用内存），且数据已达到上限时，**新写入**可能触发淘汰：按策略删掉一些 key 腾出空间。

配置在 `redis.conf` 中，例如：

```text
maxmemory 256mb
maxmemory-policy allkeys-lru
```

### 八种策略一览

| 策略 | 淘汰范围 | 规则简述 |
|------|----------|----------|
| `noeviction` | — | 不淘汰；内存满时**写命令报错**（读仍可用） |
| `allkeys-lru` | 所有 key | 从全部 key 里淘汰**最近最少使用**的 |
| `volatile-lru` | 仅带过期时间的 key | 同上，但只考虑设置了 TTL 的 key |
| `allkeys-lfu` | 所有 key | 淘汰**使用频率最低**的（Redis 4.0+） |
| `volatile-lfu` | 仅带过期时间的 key | 同上，范围限 TTL key |
| `allkeys-random` | 所有 key | **随机**淘汰 |
| `volatile-random` | 仅带过期时间的 key | 随机，范围限 TTL key |
| `volatile-ttl` | 仅带过期时间的 key | 优先淘汰 **TTL 更短**（更快过期）的 |

### 选择建议（简要）

| 场景 | 可考虑 |
|------|--------|
| 缓存，允许丢任意 key | `allkeys-lru` 或 `allkeys-lfu`（访问模式稳定时 LFU 更贴「热点」） |
| 既有持久重要数据又有缓存，希望只丢缓存 | `volatile-*`，且**重要数据不设 TTL 或单独实例** |
| 绝不自动删数据，宁愿写失败 | `noeviction`（需自己控内存或扩容） |
| 对 LRU/LFU 不敏感、实现简单 | `allkeys-random` / `volatile-random` |

**注意：** `volatile-*` 在「没有任何带 TTL 的 key」时，行为会退化为与 `noeviction` 类似（无法按策略淘汰），容易踩坑；设计时要保证有可被淘汰的 TTL key。

---

## 本章小结

| 小节 | 核心要点 |
|------|----------|
| 5.1 命名 | 推荐 `业务:对象:id[:字段]`，语义清晰、便于扫描 |
| 5.2 命令 | `EXPIRE`/`TTL`/`PERSIST` 管过期；`EXISTS`/`TYPE`/`RENAME`/`DEL` 管生命周期；生产用 `SCAN` 代替 `KEYS` |
| 5.3 过期删除 | **惰性**（访问时删）+ **定期**（抽样删），平衡正确性与内存、CPU |
| 5.4 淘汰策略 | 配 `maxmemory` 后由 `maxmemory-policy` 决定在内存满时删谁；缓存常用 `allkeys-lru`/`allkeys-lfu` |

---

## 下一章预告

**第六章** 将围绕 **Redis 持久化** 展开：RDB 快照与 AOF 日志分别是什么、各自优缺点，以及如何在「丢一点数据」与「性能」之间做选择，帮助你在部署和备份方案上有清晰思路。

---

# 第六章 持久化：数据不丢失的秘密

前几章我们学会了用 Redis 存数据、查数据。但有一个现实问题：**Redis 把数据放在内存里**，进程一停、机器一重启，内存里的东西就没了。这一章讲 **持久化（Persistence）**：怎样把内存里的数据安全地落到磁盘上，重启后还能找回来。

---

## 6.1 为什么需要持久化

### Redis 是内存数据库，重启数据就没了

```
  应用写入 Redis
       |
       v
  +------------------+
  |     内存 (RAM)    |  <-- 数据在这里，速度快
  +------------------+
       |
       |  若未做持久化：进程退出 / 断电 / 重启
       v
  +------------------+
  |   数据全部丢失    |
  +------------------+
```

- **内存**读写快，但**易失**：断电、崩溃、正常关机后，未保存到磁盘的数据都会消失。
- 很多场景（缓存可以丢、主数据在别处）可以接受丢一部分；但若 Redis 里放的是**会话、计数、队列**等不能丢的数据，就必须做持久化。

### 持久化 = 把内存数据保存到磁盘

**持久化**的含义可以概括成一句话：

> 在适当时机，把内存中的数据**以某种格式**写入**磁盘文件**；下次启动时 Redis **读取这些文件**，尽量恢复到关机前的状态。

Redis 主要提供两种方式（以及后面的混合模式）：

| 方式 | 核心思路 |
|------|----------|
| **RDB** | 某一时刻的**快照**（整库或按策略触发） |
| **AOF** | 记录**写命令**的日志，重放即可恢复 |

下面分别展开，并用 ASCII 图帮助理解流程。

---

## 6.2 RDB 快照

### 原理：定时将内存数据生成快照文件（dump.rdb）

RDB（Redis Database）把**某一时刻**的内存数据序列化后写成一个二进制文件，默认 often 名为 `dump.rdb`。

```
  时间轴上的“拍照”
  ========================>

  t1          t2          t3
  |           |           |
  v           v           v
 [快照]      [快照]      [快照]
 dump.rdb   (覆盖或轮转)  ...
```

**直观理解**：像给数据库**拍一张全景照**，恢复时相当于“回到拍照那一刻”的状态，**拍照之间的增量变化**若没有别的机制，可能会丢。

### 工作流程（ASCII）

```
                    RDB 生成流程（概念）
  +-------------------------------------------------------------+
  |  Redis 主进程                                                |
  |  +------------------+                                        |
  |  | 内存中的键值数据  |                                        |
  |  +--------+---------+                                        |
  |           |                                                  |
  |           | 触发 SAVE / BGSAVE / 满足 save 配置               |
  |           v                                                  |
  |  +------------------+      fork()      +------------------+ |
  |  | 可选：子进程路径   | ---------------> | 子进程            | |
  |  +------------------+                  | 遍历内存写磁盘    | |
  |           |                            +--------+-----------+ |
  |           |                                     |             |
  |           | 主进程仍可处理读请求；                v             |
  |           | 写请求在 COW 下复制改动的页          |             |
  |           v                                     v             |
  |     继续服务客户端                      写入 dump.rdb         |
  +-------------------------------------------------------------+
```

### 触发方式

**1. 手动命令**

| 命令 | 行为简述 |
|------|----------|
| `SAVE` | **阻塞**主进程，直到快照写完。生产环境慎用。 |
| `BGSAVE` | **后台**保存：fork 子进程写 RDB，主进程继续服务。 |

**2. 配置自动触发（redis.conf）**

通过 `save` 指令定义“在 N 秒内至少发生 M 次写”就自动 BGSAVE：

```conf
# 900 秒内至少 1 次写
save 900 1
# 300 秒内至少 10 次写
save 300 10
# 60 秒内至少 10000 次写
save 60 10000
```

多条 `save` 是 **或** 的关系：满足**任意一条**就会触发一次快照（实现上多为 BGSAVE）。

**3. 其他**

- 正常关闭 Redis（如 `SHUTDOWN`）时，常会尝试生成一次 RDB（取决于配置与版本行为）。
- 主从复制等场景也可能间接触发 RDB 传递。

### fork 子进程与 Copy-On-Write（简要说明）

`BGSAVE` 时，Redis 主进程会 **`fork()` 出一个子进程**：

```
  fork 之后瞬间
  +----------------+     +----------------+
  | 父进程（Redis） |     | 子进程          |
  | 虚拟地址空间    |     | 与父共享同一套  |
  | 指向相同物理页  |     | 物理内存页（只读）|
  +----------------+     +----------------+
           |                       |
           | 父进程继续处理写请求    | 子进程只读内存写 RDB
           v                       v
  写某 key 时：复制被改动的内存页    读到的仍是 fork 时刻视图
  (Copy-On-Write)
```

- **Copy-On-Write（写时复制）**：fork 后父子先**共享**物理页；**父进程要修改某一页**时，内核**复制该页**，父进程写新页，子进程仍读旧页。这样子进程看到的数据相当于 **fork 瞬间** 的快照。
- **注意**：若写入非常频繁，COW 会导致复制很多页，**内存与 fork 耗时**都会上升，可能抖动甚至 OOM，这是 RDB/BGSAVE 在高压写场景下的经典风险点。

### RDB 优缺点

| 优点 | 缺点 |
|------|------|
| 文件紧凑、适合备份与全量恢复 | 两次快照之间的数据可能丢失（宕机） |
| 恢复大数据集时通常比重放 AOF 快 | fork 在数据量大或写多时成本高 |
| 对客户端影响相对可控（BGSAVE） | 不适合要求“每条写都落盘”的强一致场景 |

---

## 6.3 AOF 日志

### 原理：将每条写命令追加到 appendonly.aof 文件

AOF（Append Only File）把**成功的写命令**按 Redis 协议格式**追加**到日志文件（默认 `appendonly.aof`）。重启时 Redis **从头到尾执行一遍**这些命令，重建数据集。

```
  写命令流
  ========>

  SET k1 v1  ----\
  INCR counter   +-->  追加写入 appendonly.aof
  DEL oldkey    ----/

  重启时：顺序重放 AOF -> 内存状态恢复
```

### 工作流程（ASCII）

```
                    AOF 持久化（概念）
  +-------------------------------------------------------------+
  |  客户端          Redis 主进程                                 |
  |    |                  |                                       |
  |    | 写命令            |                                       |
  |    v                  v                                       |
  |              +----------------+                               |
  |              | 执行写操作      |                               |
  |              | 修改内存       |                               |
  |              +-------+--------+                               |
  |                      |                                        |
  |                      | 根据 appendfsync 策略                 |
  |                      v                                        |
  |              +----------------+                               |
  |              | 缓冲区 -> 刷盘  | --> appendonly.aof 文件        |
  |              +----------------+                               |
  +-------------------------------------------------------------+
```

开启 AOF（`redis.conf`）示例：

```conf
appendonly yes
appendfilename "appendonly.aof"
```

### 三种刷盘策略：`appendfsync`

| 取值 | 含义 | 数据安全 | 性能 |
|------|------|----------|------|
| **always** | 每个写命令后 **fsync** | 最高，几乎不丢已确认的写 | 最慢 |
| **everysec** | 每秒 fsync 一次（默认） | 最多丢约 **1 秒** 内的写 | 平衡，常用 |
| **no** | 交给操作系统决定何时刷盘 | 可能丢更多缓冲中的数据 | 最快，风险大 |

配置示例：

```conf
# always | everysec | no
appendfsync everysec
```

### AOF 重写机制（`BGREWRITEAOF`）

AOF 会越写越长，很多中间状态其实可以**合并成更少命令**（例如对同一 key 多次修改，最终只保留最后结果）。

**AOF 重写**：生成一份**新的、更精简的 AOF**，用更少的命令表达**当前内存状态**。

```
  旧 AOF（很长）              重写后 AOF（更短）
  SET a 1                     SET a 3
  SET a 2         ----->      SET b 1
  SET a 3                     ...
  ...                         （等价于当前数据）
```

- 可自动触发（根据 `auto-aof-rewrite-percentage`、`auto-aof-rewrite-min-size` 等配置）。
- 也可手动：`BGREWRITEAOF`（后台重写）。

重写同样常用 **子进程**，期间新写入会同时记入 **AOF 重写缓冲区**，最后合并，保证不丢这段时间的写（细节实现随版本演进，初学者掌握“**瘦身 + 后台**”即可）。

### AOF 优缺点

| 优点 | 缺点 |
|------|------|
| 默认 `everysec` 下，耐久性明显好于“纯 RDB 间隔快照” | 文件通常比 RDB 大，恢复要重放命令可能较慢 |
| 可读性相对好（文本协议），便于部分排错 | 刷盘策略选错会明显影响延迟或丢数据窗口 |
| 适合更细粒度的持久化需求 | 重写期间仍有额外 CPU/磁盘开销 |

---

## 6.4 RDB vs AOF 对比

### 对比表

| 对比项 | RDB | AOF |
|--------|-----|-----|
| **存储内容** | 某一时刻内存的**快照**（二进制） | **写命令**日志 |
| **默认是否开启** | 通常默认开启或易通过 save 触发 | 需 `appendonly yes` |
| **丢数据风险** | 两次快照之间宕机可能丢较多 | `everysec` 下通常最多约 1 秒 |
| **恢复速度** | 大数据集往往 **更快** | 日志很长时可能 **较慢** |
| **文件体积** | 一般 **更小** | 易膨胀，需 **重写** |
| **磁盘压力** | 周期性集中写入 | 持续追加 + 定期重写 |

### 选择建议（初学者版）

1. **既要快恢复、又要少丢数据**：生产常见做法是 **同时开 RDB + AOF**（或下一节的混合持久化），用 AOF 保耐久性，用 RDB 做备份/快速恢复辅助（具体以运维策略为准）。
2. **能接受丢几分钟数据、只要简单备份**：可侧重 **RDB**，调大 `save` 间隔换性能（丢得更多）。
3. **几乎不能丢写**：AOF + `appendfsync always`（性能代价大）；或配合业务层双写/消息队列，不仅依赖 Redis 单机配置。
4. **纯缓存、丢了能重建**：可以关持久化或极宽松 RDB，但要明确**业务能容忍**。

---

## 6.5 混合持久化（Redis 4.0+）

### RDB + AOF 混合：取两者之长

混合持久化下，AOF 文件可以是：**前半段为 RDB 格式的快照数据**，**后半段为增量 AOF 命令**。重启时先加载 RDB 部分快速构建大部分数据，再重放后面的 AOF 增量，**兼顾恢复速度与耐久性**。

```
  混合 AOF 文件（示意）
  +------------------------+------------------------+
  | RDB 格式快照（紧凑）    | 增量 AOF 命令          |
  +------------------------+------------------------+
           |                          |
           +-------- 重启时先加载 RDB，再重放 AOF ---+
```

### 配置方式

在 `redis.conf` 中（Redis 4.0+，具体选项名以你所用版本文档为准）：

```conf
appendonly yes
appendfsync everysec

# 开启混合持久化（Redis 4.0+）
aof-use-rdb-preamble yes
```

> 提示：不同大版本配置项可能略有调整，上线前请对照官方文档与你当前的 `redis.conf` 模板。

---

## 本章小结

| 小节 | 核心要点 |
|------|----------|
| **6.1 为什么持久化** | 内存易失；持久化把数据落到磁盘以便重启恢复。 |
| **6.2 RDB** | 定时/手动快照 → `dump.rdb`；`BGSAVE` + fork + COW；快、紧凑，但可能丢两次快照间数据。 |
| **6.3 AOF** | 追加写命令；`always` / `everysec` / `no` 控制刷盘；`BGREWRITEAOF` 瘦身日志。 |
| **6.4 对比与选择** | RDB 偏备份与快速全量恢复；AOF 偏少丢数据；生产常组合使用。 |
| **6.5 混合持久化** | AOF 内嵌 RDB 头 + 增量 AOF，平衡恢复速度与数据安全。 |

---

## 下一章预告

**第七章：常见应用场景实战**——将把前面学过的数据结构、持久化与性能意识结合起来，用贴近业务的例子（如缓存、会话、限流、排行榜等）走一遍**怎么设计键、怎么选型、要注意哪些坑**，让你在“会用命令”的基础上，进一步做到“会用在项目里”。

---

# 第七章 常见应用场景实战

前面几章你已经学会了 Redis 的数据类型和基本命令。从本章开始，我们聚焦**真实项目里怎么用 Redis**：缓存怎么防坑、锁怎么用、Session 怎么共享、接口怎么限流。这些也是面试里常被问到的「实战题」。

---

## 7.1 缓存穿透

### 问题描述

**缓存穿透**指：业务要查的数据**在数据库里也不存在**，缓存里自然也没有。于是每次请求都会「穿透」缓存，直接打到数据库。

```
客户端                    Redis 缓存              数据库
   |                          |                      |
   |-- 查 id=99999 商品 ------>|  miss (无此 key)     |
   |                          |--------------------->|  查询
   |                          |                      |  无结果
   |<-------------------------|<---------------------|
   |
   (恶意或异常请求可反复用「不存在的 id」轰炸数据库)
```

**典型危害**：数据库压力骤增，甚至被拖垮；若有人故意构造大量不存在的 key，相当于一种简单的攻击面。

### 解决方案

| 方案 | 思路 | 适用场景 |
|------|------|----------|
| **缓存空值** | 查库无结果时，仍往 Redis 写一条短 TTL 的占位（如空 JSON、`NULL`） | 实现简单，适合大多数业务 |
| **布隆过滤器** | 请求先到布隆过滤器判断「可能存在吗」，不可能则直接返回，不打库 | 数据量大、可接受一定误判（误判为存在时仍会查库） |

二者可**组合**：布隆过滤器挡掉大部分非法 key，少量漏网之鱼再用空值缓存兜底。

### 示例 / 伪代码

**方案 A：缓存空值**

```text
function getProduct(id):
    cacheKey = "product:" + id
    cached = redis.GET(cacheKey)
    if cached == "__NULL__":   // 约定：表示「已确认不存在」
        return null
    if cached != null:
        return deserialize(cached)

    row = db.query("SELECT * FROM product WHERE id = ?", id)
    if row == null:
        // 空值也要缓存，但 TTL 要短，避免长期占内存、也避免以后真有数据却读不到
        redis.SETEX(cacheKey, 60, "__NULL__")
        return null

    redis.SETEX(cacheKey, 3600, serialize(row))
    return row
```

**方案 B：布隆过滤器（概念）**

```text
// 初始化：把所有合法 id（或全表主键）加入布隆过滤器
bloom.add(all_valid_ids)

function getProduct(id):
    if not bloom.mightContain(id):
        return null   // 高概率不存在，直接返回，不打库不打缓存

    // 仍可能误判为存在，后面走正常缓存 + 数据库逻辑
    ...
```

Redis 4.0+ 可通过 **RedisBloom** 模块使用布隆过滤器；没有模块时可在应用内用 Guava、Redisson 等实现。

---

## 7.2 缓存击穿

### 问题描述

**缓存击穿**针对的是**单个热点 key**：该 key **存在过且很热门**，但在某一时刻**过期了**。过期瞬间，大量并发请求同时发现缓存未命中，**一齐涌向数据库**去查同一条数据。

```
时间线：

  ... 热点 key 有效 ...
         |
         v
    [key 过期]  <-- 临界点
         |
    +----+----+----+----+
    |    |    |    |    |   大量线程同时 miss
    v    v    v    v    v
              数据库（同一查询被放大 N 倍）
```

与「穿透」的区别：**击穿**是「曾经有、过期了」；**穿透**是「本来就没有，永远查不到」。

### 解决方案

| 方案 | 思路 | 注意点 |
|------|------|--------|
| **互斥锁（单飞）** | 只有一个线程去回源，其它线程短暂等待或重试读缓存 | 需设置锁超时，避免死锁 |
| **逻辑过期** | Redis 里不依赖 TTL 删数据，而是在值里带「逻辑过期时间」，过期后异步刷新，读时仍可返回旧值 | 可能短暂读到旧数据，适合可容忍最终一致的热点 |

**永不过期 + 后台更新**也可视为逻辑过期的一种变体。

### 示例 / 伪代码

**互斥锁（推荐理解用「SET NX EX」）**

```text
function getHotProduct(id):
    cacheKey = "product:hot:" + id
    lockKey = "lock:product:hot:" + id

    val = redis.GET(cacheKey)
    if val != null:
        return deserialize(val)

    // 尝试抢锁，只有抢到的人去查库
    if redis.SET(lockKey, requestId, "NX", "EX", 10):
        try:
            row = db.query(...)
            redis.SETEX(cacheKey, 3600, serialize(row))
            return row
        finally:
            // 释放锁须校验 value，见 7.4，这里用 Lua 更安全
            releaseLock(lockKey, requestId)
    else:
        // 未抢到锁：稍等再读缓存，或有限次自旋
        sleep(50ms)
        return getHotProduct(id)   // 或循环读缓存若干次
```

**逻辑过期（示意）**

```text
// 值结构: { "data": {...}, "expireAt": 1710000000 }

function getHotProductLogical(id):
    raw = redis.GET(cacheKey)
    obj = json.parse(raw)
    now = currentTimeSeconds()

    if obj.expireAt > now:
        return obj.data

    // 已逻辑过期：先返回旧数据（可选），同时只让一个请求去异步刷新
    if tryAcquireRefreshLock():
        async refreshFromDb(id)

    return obj.data   // 用户仍拿到旧值，数据库不被瞬时打爆
```

---

## 7.3 缓存雪崩

### 问题描述

**缓存雪崩**指**大面积缓存同时失效**或 **Redis 本身不可用**，导致请求几乎**全部落到数据库**，数据库压力陡增甚至宕机。

常见诱因：

1. **大量 key 使用相同或相近的 TTL**，同一时刻集体过期。  
2. **Redis 宕机、网络分区**，整层缓存不可用。  
3. 与「击穿」关系：雪崩往往是**很多 key** 或**整实例**的问题；击穿是**单个热点 key** 的问题。

```
        正常：大部分请求命中 Redis
              |
              v
        [ 集体过期 / Redis 挂 ]
              |
              v
        几乎所有请求 --> 数据库
              |
              v
        数据库过载 / 宕机  -->  业务雪崩
```

### 解决方案

| 方案 | 作用 |
|------|------|
| **随机过期时间** | `TTL = 基础值 + random(0, 300)` 秒，避免同一秒过期 |
| **集群 / 主从 / 哨兵** | 提高 Redis 可用性，单点故障影响面缩小 |
| **限流、降级、熔断** | 保护数据库：排队、返回默认值、关闭非核心功能 |
| **多级缓存** | 本地缓存 + Redis，减轻对 Redis 与 DB 的依赖（架构更重） |

### 示例 / 伪代码

**随机 TTL**

```text
baseTtl = 3600   // 1 小时
jitter = randomInt(0, 300)   // 0~5 分钟随机
redis.SETEX(cacheKey, baseTtl + jitter, value)
```

**限流（与 7.6 呼应）**：在网关或应用入口对「回源」或「全站读」做限流，雪崩时至少保住数据库不被瞬间打死。

---

## 7.4 分布式锁

### 问题描述

在多台应用服务器上，要避免**同一时刻多个进程**执行互斥任务（例如只让一个实例去刷新缓存、扣库存），需要**分布式锁**。Redis 因单线程执行命令、性能高，常被用来实现锁。

### 解决方案：`SET key value NX EX`

核心命令语义：

- **NX**：仅当 key 不存在时才设置成功（互斥）。  
- **EX**：设置过期时间（秒），防止进程崩溃导致锁永远不释放。

```text
SET lock:order:123 <唯一值> NX EX 30
```

- 返回 `OK`：拿到锁。  
- 返回 `(nil)`：未拿到锁。

### 注意事项

| 要点 | 说明 |
|------|------|
| **唯一 value** | 每个持有者用 UUID 等唯一串；释放时**只有 value 匹配**才删除，防止误删别人的锁 |
| **过期时间** | 要大于「临界区」典型执行时间，并考虑时钟与 GC 停顿；过短可能锁提前失效 |
| **释放锁原子性** | 不能用「GET 比对再 DEL」两条命令（中间可能被别的客户端插队），应使用 **Lua 脚本** 一次执行「比较 value + DEL」 |

**Lua 释放锁（逻辑示意）**

```lua
-- KEYS[1] = lock key, ARGV[1] = 加锁时的唯一 value
if redis.call("GET", KEYS[1]) == ARGV[1] then
    return redis.call("DEL", KEYS[1])
else
    return 0
end
```

### Redlock（简要提及）

在**单机 Redis** 上，主从异步复制时，极端情况下可能出现锁在 master 上建立后 master 宕机、slave 尚未同步而丢锁的问题。**Redlock** 是 Redis 官方文档中描述的一种在多**独立** Redis 节点上投票多数通过才算加锁的算法，用于提高在**多节点**场景下的安全性；实现复杂，生产环境常用 **Redisson** 等库封装，并需理解其适用边界与争议（网络延迟、时钟等）。入门阶段掌握 **`SET NX EX` + 唯一值 + Lua 释放** 即可应对大部分面试与简单场景。

---

## 7.5 Session 共享

### 问题描述

用户登录后，Session 默认存在**单台应用服务器**内存中。若使用**负载均衡**把请求打到多台机器，会出现：

- 第一次请求在 A 机登录，Session 在 A；  
- 下一次请求到 B 机，B 没有 Session → **被认为未登录**。

```
        用户
          |
          v
    [ 负载均衡 ]
     /    |    \
    v     v     v
   应用A  应用B  应用C
   Session 只在 A 上  -->  需要「共享」Session 存储
```

### 解决方案

把 Session **外置**到**所有应用都能访问**的存储：**Redis** 是常见选择（低延迟、支持过期）。

**大致流程**：

1. 用户登录成功，生成 `sessionId`（如 Cookie 中的 `JSESSIONID`）。  
2. 将 Session 内容序列化后写入 Redis，key 形如 `spring:session:sessions:<id>`（具体前缀因框架而异）。  
3. 后续请求带上 Cookie，任意一台应用根据 id 从 **Redis 读取** Session，**与哪台机器无关**。

### Spring Session + Redis（简要说明）

在 Spring Boot 项目中：

- 引入 **Spring Session Data Redis** 与 **Redis** 依赖。  
- 配置 Redis 连接。  
- 使用 `@EnableRedisHttpSession` 或等效自动配置。

效果：**HttpSession** 的读写由框架代理到 Redis，开发者仍可用 `session.setAttribute` / `getAttribute`，多台实例自动共享登录状态。

```text
// 伪配置思路（具体依赖版本以官方文档为准）
// 1. 依赖: spring-session-data-redis, spring-boot-starter-data-redis
// 2. application.yml: spring.redis.host / port
// 3. @EnableRedisHttpSession  // 或在 Spring Boot 3 中使用对应的 RedisSession 配置类
```

**小结**：Session 共享的本质是 **「会话状态中心化」**；Redis 负责存、负责过期（与业务 Session 超时一致）。

---

## 7.6 接口限流（滑动窗口）

### 问题描述

需要限制每个用户（或每个 IP）在**一段时间窗口内**的请求次数，例如「每分钟最多 60 次」。**滑动窗口**相对固定窗口更平滑：任意连续 1 分钟内的请求数都不超过阈值。

### 解决方案：Sorted Set（ZSET）

**思路**：

- Key：例如 `rate:user:10086`。  
- Member：每次请求可用**唯一 id**（如 UUID）或「时间戳+随机串」，避免 member 冲突。  
- Score：**请求时间戳**（毫秒或秒，全程统一即可）。

每次请求：

1. **ZREMRANGEBYSCORE** 删掉窗口以外的记录（`score < now - window`）。  
2. **ZCARD** 看当前窗口内数量；若 ≥ 限额则拒绝。  
3. **ZADD** 加入本次请求，**EXPIRE** 设置 key 过期（略大于窗口即可，防止冷 key 常驻）。

### redis-cli 命令示例

以下用**秒级时间戳**，窗口 **60 秒**，限额 **5 次**（演示用小数字）。

```text
# 变量示意（实际在脚本/程序里拼接）
# now = 当前 Unix 秒
# window = 60
# limit = 5
# key = rate:demo:1

# 1) 清除 60 秒之前的记录
ZREMRANGEBYSCORE rate:demo:1 0 <now-60>

# 2) 查看当前窗口内数量
ZCARD rate:demo:1

# 3) 若 ZCARD < 5，则允许并记录本次请求（member 需唯一）
ZADD rate:demo:1 <now> <唯一member例如 uuid>
EXPIRE rate:demo:1 120
```

**伪代码**

```text
function allowRequest(userId):
    key = "rate:user:" + userId
    now = nowSeconds()
    window = 60
    limit = 100

    redis.ZREMRANGEBYSCORE(key, 0, now - window)
    count = redis.ZCARD(key)
    if count >= limit:
        return false

    redis.ZADD(key, now, now + ":" + randomUuid())
    redis.EXPIRE(key, window * 2)
    return true
```

**说明**：高并发下可对同一用户用 **Lua 脚本**把「删旧、计数、ZADD、EXPIRE」打包成原子操作，避免竞态。生产环境也可结合 **令牌桶 / 漏桶**（Redis Cell 模块等）做更精细的限流。

---

## 本章小结

| 主题 | 核心问题 | 主要手段 | 与相邻概念区分 |
|------|----------|----------|----------------|
| **缓存穿透** | 查不存在的数据，反复打库 | 空值缓存、布隆过滤器 | 数据**库里也没有** |
| **缓存击穿** | 热点 key 过期瞬间并发打库 | 互斥锁、逻辑过期 | **单个热点**、曾存在 |
| **缓存雪崩** | 大量 key 同时失效或 Redis 不可用 | 随机 TTL、高可用、限流降级 | **面**上的问题 |
| **分布式锁** | 多实例互斥 | `SET NX EX`、唯一值、Lua 释锁 | Redlock 多节点进阶 |
| **Session 共享** | 多机登录态一致 | Redis 存 Session；Spring Session | 状态外置 |
| **滑动窗口限流** | 平滑限制调用频率 | ZSET + 时间戳 score | 可 Lua 原子化 |

**记忆口诀**：穿透是「**没有还查**」，击穿是「**热点过期**」，雪崩是「**一起挂**」。

---

## 下一章预告

**第八章：事务与 Lua 脚本**

你将学习 Redis 中 **MULTI / EXEC / WATCH** 的事务模型（与关系型数据库事务的差异）、**乐观锁**思路，以及如何用 **Lua 脚本**在服务端一次执行多条逻辑，保证原子性——第七章里释放分布式锁、限流脚本都会与这些内容紧密衔接。我们下一章见。

---

# 第八章 事务与 Lua 脚本

前面章节里，我们多数时候是「一条命令一条命令」地操作 Redis。有些场景下，你希望**多条命令要么一起生效，要么都不生效**——听起来像数据库里的「事务」。Redis 也提供了事务能力，但它的语义和传统关系型数据库**并不相同**。

本章先讲清 Redis 事务怎么用、能做什么、**不能**做什么；再介绍 **Lua 脚本**，它是许多「必须原子执行」场景下的推荐做法。

---

## 8.1 Redis 事务基础

### MULTI / EXEC / DISCARD 基本用法

| 命令 | 作用 |
|------|------|
| `MULTI` | 开启事务：之后的命令**先入队**，不立即执行 |
| `EXEC` | 执行队列中**所有**命令，并清空事务状态 |
| `DISCARD` | **放弃**队列，不执行任何已入队的命令 |

典型顺序：

```
客户端                    Redis 服务器
   |                           |
   |-------- MULTI ---------->|  标记：进入事务
   |<-------- OK -------------|
   |                           |
   |-------- SET a 1 -------->|  入队（不执行）
   |<-------- QUEUED ----------|
   |-------- INCR b --------->|  入队
   |<-------- QUEUED ----------|
   |                           |
   |-------- EXEC ------------>|  依次执行队列中的命令
   |<-------- [OK, 1] ---------|  返回每个命令的结果
```

要点：**从 MULTI 到 EXEC 之间**，普通写读命令只是**排队**；真正执行发生在 `EXEC` 时。

### 命令入队 → 一次性执行的流程

```
        MULTI
          |
          v
    +-------------+
    |  命令入队    |  <-- SET / GET / INCR ... 都变成 QUEUED
    +-------------+
          |
    +-----+-----+
    |           |
    v           v
 DISCARD      EXEC
 (清空放弃)   (顺序执行全部)
```

- 入队阶段若某条命令**语法错误**（Redis 在入队时就能发现），可能影响整个事务行为（见 8.3）。
- `EXEC` 成功后，队列中的命令按**入队顺序**依次执行。

### redis-cli 完整示例

在终端连接 Redis 后可直接演练：

```text
127.0.0.1:6379> MULTI
OK
127.0.0.1:6379(TX)> SET book:1:stock 100
QUEUED
127.0.0.1:6379(TX)> INCR book:1:sales
QUEUED
127.0.0.1:6379(TX)> EXEC
1) OK
2) (integer) 1
```

`redis-cli` 在事务中会显示 `(TX)`，提示当前处于事务模式。`EXEC` 的返回值是一个**数组**，与入队命令**一一对应**。

---

## 8.2 WATCH 实现乐观锁

事务默认**不知道**别的客户端有没有改过你关心的键。若你要实现「**读到的值没被别人改过，再提交修改**」，需要 **`WATCH`**。

### WATCH + MULTI + EXEC 模式

```
1. WATCH key1 key2 ...   -- 监视这些键
2. 读数据（普通命令，在 MULTI 之外）
3. MULTI
4. 根据读到的值决定写入命令（入队）
5. EXEC
```

- 若在 `WATCH` 之后、`EXEC` 之前，**任意被监视的键被其他客户端修改**，则 **`EXEC` 返回空**（事务不执行）。
- 应用层收到空结果后，通常**重试**：重新 WATCH、再读、再 MULTI、再 EXEC。

```
  客户端 A                    客户端 B
      |                           |
      |-- WATCH stock ----------->|
      |-- GET stock (=10) ------->|
      |-- MULTI ----------------->|
      |-- DECRBY stock 1 (排队) ->|
      |                           |-- DECRBY stock 5 (先执行)
      |-- EXEC ----------------->|  若 stock 被 B 改过 → EXEC 失败
      |<-- (nil) 或 空数组 -------|
```

### 示例：并发扣减库存

逻辑：只有库存 ≥ 购买数量时才扣减。

```text
WATCH inventory:sku001
GET inventory:sku001
# 应用判断: 若值 >= n 则:
MULTI
DECRBY inventory:sku001 n
EXEC
# 若 EXEC 返回空，说明期间库存键被改过，重试整个流程
```

注意：`GET` 与业务判断应在 **`MULTI` 之外**完成；真正修改放在 `MULTI`～`EXEC` 里，这样 `WATCH` 才能检测到冲突。

---

## 8.3 Redis 事务的特点与局限

### 不支持回滚（与 MySQL 事务对比）

| 对比项 | MySQL 等关系库事务 | Redis 事务 |
|--------|-------------------|------------|
| ACID | 通常强调原子性 + 可回滚 | **无回滚** |
| 出错后 | 可 ROLLBACK | 已执行的命令**不会撤销** |
| 典型用途 | 强一致业务数据 | 高性能缓存、简单批处理 |

Redis 的「原子性」含义是：**EXEC 时队列里的命令连续执行，中间不会插入其他客户端的命令**；并不是说「有一条失败就全部作废」。

### 编译错误 vs 运行错误

- **入队前/入队时的错误**（命令名错误、参数个数不对等）：Redis 可能**拒绝入队**或标记事务有问题，导致 **`EXEC` 整体不执行**（具体行为与版本、错误类型有关，以实际为准）。
- **运行期错误**（如对字符串执行 `INCR`）：**该条命令失败**，但**同事务中其他已排队命令仍会执行**，且**没有回滚**。

初学者务必记住：**不要把 Redis 事务当成「可回滚的银行转账」模型。**

### 为什么 Redis 选择不支持回滚

设计上的考量大致包括：

- **简单与性能**：回滚需要日志与复杂状态，与 Redis 追求低延迟、实现简单的目标不一致。
- **错误多为编程错误**：官方文档倾向认为运行期错误应通过**修复代码**解决，而不是在服务器里模拟数据库式回滚。
- **使用场景**：多数缓存场景允许用业务层或 Lua 表达更精确的原子逻辑，而不是依赖通用两阶段提交。

---

## 8.4 Lua 脚本 —— 原子性操作的正确姿势

当你需要「**读-判断-写**在同一次原子执行中完成」，且逻辑稍复杂时，**Lua 脚本**往往比「事务 + WATCH」更合适：整个脚本在 Redis 里**单线程执行**，**天然原子**。

### EVAL 命令基本语法

```text
EVAL script numkeys key [key ...] arg [arg ...]
```

| 部分 | 含义 |
|------|------|
| `script` | Lua 源码字符串 |
| `numkeys` | 后面紧跟的 **key 参数个数** |
| `key ...` | 脚本中通过 `KEYS[1]`、`KEYS[2]` 引用 |
| `arg ...` | 脚本中通过 `ARGV[1]`、`ARGV[2]` 引用 |

示例（Lua 内设置一个键）：

```bash
EVAL "return redis.call('SET', KEYS[1], ARGV[1])" 1 mykey hello
```

### redis.call() 在 Lua 中操作 Redis

- `redis.call('命令名', ...)`：调用 Redis 命令，**错误会传播给 EVAL 的调用方**（行为与直接执行该命令类似）。
- `redis.pcall(...)`：错误以 Lua 表形式返回，便于在脚本内捕获处理。

脚本中应优先使用 **`KEYS` / `ARGV`** 传入键名和参数，避免在脚本里硬编码键名，便于集群与维护。

### 示例 1：原子性释放分布式锁

场景：只有「当前持有者」才能删锁（防止误删别人的锁）。常见做法是用 Lua 保证 **GET 判断与 DEL 原子**。

```lua
-- KEYS[1]: 锁的 key
-- ARGV[1]: 期望的 token（如 UUID）
if redis.call('GET', KEYS[1]) == ARGV[1] then
  return redis.call('DEL', KEYS[1])
else
  return 0
end
```

调用（示意）：

```bash
EVAL "<上面整段脚本>" 1 mylock:user:1001 <your-uuid-token>
```

若不用 Lua，先 `GET` 再 `DEL` 可能被别的客户端插队，导致安全问题。

### 示例 2：原子性限流

思路：用滑动窗口或简单计数器，在**一次脚本**里完成「读当前计数 → 判断是否超限 → 增加计数/设置过期」。

下面是一个**简化示意**（固定窗口计数，便于理解；生产可再优化）：

```lua
-- KEYS[1]: 限流 key，如 rate:user:1001
-- ARGV[1]: 窗口内最大请求数
-- ARGV[2]: 窗口秒数
local current = redis.call('GET', KEYS[1])
if current == false then
  redis.call('SET', KEYS[1], 1, 'EX', tonumber(ARGV[2]))
  return 1
end
current = tonumber(current)
if current >= tonumber(ARGV[1]) then
  return 0
end
redis.call('INCR', KEYS[1])
return 1
```

返回值 `1` 表示允许，`0` 表示拒绝。整段逻辑在执行期间不会被其他命令打断。

### Lua 脚本 vs 事务的对比与选择

| 维度 | Redis 事务 | Lua 脚本 |
|------|------------|----------|
| 原子范围 | EXEC 时连续执行队列 | **整段脚本**一次跑完 |
| 条件分支 | 困难（不能根据上一条结果在服务端分支） | **可以** if/while |
| 与「读改写」 | 常配合 WATCH，可能重试 | **单次原子**，一般无需 WATCH |
| 复杂度 | 适合简单批量命令 | 适合锁、限流、库存校验等 |
| 注意点 | 无回滚、语义不同于 SQL | 脚本宜短，避免长时间占用 |

**实用建议**：

- 只是「多条命令一起执行、无复杂判断」→ **事务**够用。
- 「必须先读再算再写，且中间不能被打断」→ 优先 **Lua**（或 Redis 6+ 的 **Function**，思路类似）。

---

## 本章小结

| 小节 | 核心要点 |
|------|----------|
| 8.1 事务基础 | `MULTI` 入队、`EXEC` 一次执行、`DISCARD` 放弃；`redis-cli` 中显示 `(TX)` |
| 8.2 WATCH | 乐观锁；被监视键在 EXEC 前被他人修改则 EXEC 失败，常配合重试 |
| 8.3 特点与局限 | **无回滚**；编译/入队错误与运行错误行为不同；与 MySQL 事务语义不同 |
| 8.4 Lua | `EVAL` + `redis.call`；释放锁、限流等「读改写原子」场景的常用方案 |
| 选型 | 简单批量用事务；复杂原子逻辑用 Lua |

---

## 下一章预告

**第九章：发布/订阅**将介绍 Redis 的 **PUBLISH**、**SUBSCRIBE** 等能力：如何把消息从发布者送到多个订阅者，它与消息队列有什么异同，以及在使用时要注意的网络与可靠性问题。我们下一章见。

---

# 第九章 发布/订阅（Pub/Sub）

发布/订阅（Publish/Subscribe，简称 Pub/Sub）是 Redis 提供的一种**消息广播**能力：发送方把消息发到某个「频道」，所有正在订阅该频道的客户端都会立刻收到。本章介绍概念、常用命令、典型场景与局限，并和 Stream 做简要对比，便于你选对工具。

---

## 9.1 什么是发布/订阅模式

### 概念

- **发布者（Publisher）**：向指定频道发送消息，不关心谁会收到。
- **频道（Channel）**：一个字符串名字，类似「话题」或「房间名」。
- **订阅者（Subscriber）**：监听一个或多个频道，有新消息时由 Redis 推送给客户端。

可以把 Redis 看成中间的**交换机**：发布者只对接频道，订阅者只对接频道，彼此不需要知道对方是谁。

### ASCII 示意图

```
                    +------------------+
   Publisher A ---->|                  |
                    |     Redis        |---- Subscriber 1  (订阅 news)
   Publisher B ---->|   (Pub/Sub)      |
                    |                  |---- Subscriber 2  (订阅 news)
                    +------------------+
                            |
                            +----------> Subscriber 3  (订阅 weather)
```

上图表示：多个发布者可以向不同频道发消息；每个订阅者只接收自己订阅的频道上的消息。

### 与消息队列的区别

| 对比项 | Pub/Sub（Redis） | 典型消息队列（如 RabbitMQ、Kafka 等） |
|--------|------------------|--------------------------------------|
| 消息是否被「消费掉」 | 广播给所有当前订阅者，**不排队留存** | 通常有队列/分区，消费者按策略拉取或投递 |
| 离线能否收到历史消息 | **不能**（未订阅时发的消息收不到） | 常可持久化，消费者可稍后补消费 |
| 是否保证送达 | **不保证**（无 ACK） | 常有确认、重试、死信等机制 |
| 典型用途 | 实时通知、广播、简单解耦 | 可靠异步任务、削峰、事件溯源等 |

**一句话**：Pub/Sub 像「广播电台」——当时开着收音机的人才能听见；消息队列像「信箱」——信可以暂存，你晚点来取。

---

## 9.2 基本命令

### SUBSCRIBE / PUBLISH / UNSUBSCRIBE

| 命令 | 作用 |
|------|------|
| `SUBSCRIBE channel [channel ...]` | 订阅一个或多个频道，**阻塞**等待消息 |
| `PUBLISH channel message` | 向频道发布一条字符串消息，返回收到推送的客户端数量 |
| `UNSUBSCRIBE [channel ...]` | 取消订阅；不写频道则取消当前连接上的所有订阅 |

注意：进入 `SUBSCRIBE` 状态后，该 `redis-cli` 连接主要用于收消息，一般不再混用普通读写命令（行为以客户端实现为准）。

### PSUBSCRIBE（模式匹配订阅）

| 命令 | 作用 |
|------|------|
| `PSUBSCRIBE pattern [pattern ...]` | 按**模式**订阅，如 `news.*` 可匹配 `news.sport`、`news.tech` |
| `PUNSUBSCRIBE [pattern ...]` | 取消模式订阅 |

模式支持 `*`（任意字符）、`?`（单个字符）、`[abc]`（字符集）等 glob 风格（与 Redis 文档一致）。

### 用两个 redis-cli 终端演示完整流程

**终端 1（订阅者）**——先打开，执行订阅：

```text
127.0.0.1:6379> SUBSCRIBE chat.room1
Reading messages... (press Ctrl-C to quit)
1) "subscribe"
2) "chat.room1"
3) (integer) 1
```

之后该终端会**阻塞**，等待消息。

**终端 2（发布者）**——另开一个 `redis-cli`，发布消息：

```text
127.0.0.1:6379> PUBLISH chat.room1 "大家好"
(integer) 1
```

返回的 `1` 表示有 1 个客户端收到了这条推送。

**回到终端 1**，会看到类似输出：

```text
1) "message"
2) "chat.room1"
3) "大家好"
```

取消订阅可在订阅连接上执行（若你的客户端支持在订阅状态下输入命令）：

```text
UNSUBSCRIBE chat.room1
```

若需**模式订阅**示例，在终端 1 可改用：

```text
PSUBSCRIBE news.*
```

终端 2 执行：

```text
PUBLISH news.tech "Redis 更新"
PUBLISH news.sport "赛况"
```

两条都会推给匹配 `news.*` 的客户端。

---

## 9.3 适用场景

| 场景 | 说明 |
|------|------|
| **实时通知** | 后台任务完成、订单状态变更等，推给当前在线的管理端或用户端（需配合 WebSocket 等把消息送到浏览器） |
| **聊天室 / 房间广播** | 同一频道即同一房间，多人在线时即时看到消息（仍需应用层处理用户、鉴权、持久化若需要） |
| **配置或缓存失效广播** | 多实例应用订阅 `config:reload`，一台改配置后 `PUBLISH`，各实例刷新本地缓存 |

共同点：**强调实时、可多订阅者同时收到**，且能接受「没收到的消息就丢了」这一前提。

---

## 9.4 局限性

1. **消息不持久化，离线消息丢失**  
   订阅者若当时未连接，期间发布的消息**不会**补发。Redis 不把 Pub/Sub 消息写入 RDB/AOF 作为「可回放」的队列。

2. **没有消息确认机制**  
   推送出去即结束，没有消费者 ACK；网络抖动或客户端崩溃可能导致**静默丢消息**，Redis 不会替你重试。

3. **不适合可靠消息传递**  
   不能做「至少一次投递」「顺序强保证（多频道/多实例下）」等队列级语义。若业务要求**必达、可审计、可堆积**，应使用 **Redis Stream**、专业 MQ 或数据库 Outbox 等方案。

理解这三点，可以避免在错误场景里误用 Pub/Sub。

---

## 9.5 Pub/Sub vs Stream 对比

Stream 是 Redis 5.0 引入的**日志型**数据结构，支持消费组、待处理列表（PEL）等，更接近「可持久、可重试」的消息流。

| 对比项 | Pub/Sub | Stream |
|--------|---------|--------|
| 数据是否持久在 Redis 中 | 否（仅在线推送） | 是（可设置 maxlen 等策略） |
| 离线后能否补读历史 | 不能 | 可以（按 ID 范围读） |
| 消费组 / 竞争消费 | 无 | 有（`XREADGROUP` 等） |
| 确认与重试 | 无 | 有（ACK、PEL 中未确认消息） |
| 实现复杂度 | 低 | 相对较高 |
| 典型用途 | 实时广播、简单通知 | 任务队列、事件流、需可靠性的场景 |

**选择建议**：只要实时广播、允许丢消息，用 Pub/Sub；要**堆积、重放、组内分摊、ACK**，优先考虑 Stream 或其他 MQ。

---

## 本章小结

| 小节 | 要点 |
|------|------|
| 9.1 模式 | 发布者 → 频道 → 订阅者；与消息队列不同，偏广播、不存消息 |
| 9.2 命令 | `SUBSCRIBE` / `PUBLISH` / `UNSUBSCRIBE`；`PSUBSCRIBE` 模式订阅；两终端可快速演示 |
| 9.3 场景 | 实时通知、聊天广播、配置/缓存失效广播 |
| 9.4 局限 | 不持久、无 ACK、不可靠 |
| 9.5 对比 Stream | 要可靠与可回放选 Stream（或 MQ）；要简单实时广播选 Pub/Sub |

---

## 下一章预告

**第十章：主从复制与高可用**将介绍 Redis 主从架构如何同步数据、读写分离的基本思路，以及哨兵（Sentinel）等与高可用相关的概念，帮助你理解单机之外的部署方式。

---

# 第十章 主从复制与高可用

前几章我们主要在**单机 Redis** 上练习命令与数据结构。在生产环境里，数据往往要扛住更大流量、更高可用性，这时就会用到**多节点部署**。本章用概念和原理帮你建立整体图景：**主从复制、哨兵、集群**分别解决什么问题，以及它们如何组合成常见的生产架构。

---

## 10.1 为什么需要多节点

单机 Redis 简单好懂，但放到真实业务里会遇到三类典型问题。

### 单点故障（Single Point of Failure）

只有一台机器时，进程崩溃、机器宕机、机房网络抖动，都会导致**整库不可用**。业务若强依赖缓存或会话，影响面会很大。

```
        客户端
           |
           v
    +-------------+
    |  单机 Redis  |  <-- 挂了 = 全挂
    +-------------+
```

### 容量瓶颈

内存有上限。数据量或热点集合变大后，**一台机器的内存**可能装不下，或单机 CPU/网络成为瓶颈。

### 读压力

很多场景是**写少读多**。若所有读写都压在一台主库上，读请求很容易把单机打满；而数据本身可以多份只读副本分担读流量。

**小结**：多节点的核心动机可以记成三句话——**抗故障、扩容量、分担读**（具体用哪种架构，见 10.5 节对比）。

---

## 10.2 主从复制

**主从复制（Replication）** 的含义是：一台 **主节点（Master）** 负责接收写操作；一台或多台 **从节点（Replica / Slave）** 复制主节点的数据，一般用于读扩展和备份。从节点默认是只读的（可配置，但生产上常见做法是读主写从或读写分离时读从）。

### 原理概览：全量同步 + 增量同步

初次建立复制关系时，通常先做一次**全量同步**（把主上的数据快照传给从），之后主上每条会改变数据的命令再**增量**传给从，从本地重放这些命令，数据就与主保持一致（在复制正常的前提下）。

```
  建立复制 / 断线重连后需要补数据时
  =====================================

      Master                         Replica
        |                               |
        |---- RDB 或类似全量数据 ------->|  全量：先对齐“底稿”
        |                               |
        |---- 写命令流（增量） --------->|  增量：持续追平
        |                               |
        v                               v
     接受写                           重放命令，只读对外
```

**初学者只需记住**：

| 阶段     | 作用 |
|----------|------|
| 全量同步 | 让从节点快速拥有一份与主接近一致的数据基线 |
| 增量同步 | 主上新增的写以命令形式持续同步到从 |

若网络长时间中断，可能再次触发全量或大规模补数据，这是复制机制的自然结果；本章不展开参数与调优。

### REPLICAOF / SLAVEOF 命令

从节点要“跟随”哪个主，需要显式配置或命令指定：

- **`REPLICAOF <host> <port>`**：让当前实例成为指定地址实例的从节点（Redis 5 起推荐用语）。
- **`SLAVEOF <host> <port>`**：老命令，语义与 `REPLICAOF` 相同，仍兼容。
- **`REPLICAOF NO ONE`**：取消复制，把自己变回独立的主（在手动切换等场景会见到概念）。

配置通常在配置文件里写 `replicaof host port`，或在运行时发送上述命令。**原理上**就是：从向主注册，主把数据与命令流推（或配合拉取机制）给从。

### 读写分离的基本思路

```
              写请求
                |
                v
         +-------------+
         |   Master    |
         +-------------+
          /     |     \
   读请求      读请求    读请求
      |         |         |
      v         v         v
  +--------+ +--------+ +--------+
  |Replica1| |Replica2| |Replica3|
  +--------+ +--------+ +--------+
```

- **写**：只打主（保证一份写入源，避免冲突）。
- **读**：可以打到从，**分散读压力**。

**注意（概念层）**：主从复制是**异步**的，读从可能读到**略微过期**的数据；对一致性要求极高的读，仍可能要读主或配合业务策略。这是使用读写分离时脑子里要有的一根弦。

**主从模式的局限**：主节点故障时，**不会自动**把某个从提升为新主并让全局改连——这需要 **哨兵** 或人工介入。

---

## 10.3 哨兵模式（Sentinel）

### 要解决什么问题？

纯主从架构下，主挂了之后：谁来宣布“新主是谁”？应用配置的连接地址怎么变？**哨兵（Sentinel）** 用来在**主从结构之上**做**监控与自动故障转移**，让系统在不人工改配置的情况下尽量自动恢复。

### 哨兵的三大功能

| 功能 | 含义（入门理解） |
|------|------------------|
| **监控** | 周期性检查主、从、其它哨兵是否按预期工作 |
| **通知** | 某实例异常时，可通过订阅等机制通知管理员或其它系统 |
| **自动故障转移** | 主不可用时，选举一个从为新主，并令其它从改跟新主；同时告诉客户端应连哪台主 |

### 架构示意（哨兵集群 + 一主多从）

```
                    应用 / 客户端
                         |
            +------------+------------+
            |  先问 Sentinel 要“当前主”地址   |
            +------------+------------+
                         |
     +-------------------+-------------------+
     |                   |                   |
     v                   v                   v
+----------+        +----------+        +----------+
|Sentinel 1|        |Sentinel 2|        |Sentinel 3|
+----------+        +----------+        +----------+
     |                   |                   |
     +-------------------+-------------------+
                         | 监控 & 投票
                         v
                  +-------------+
                  |   Master    |
                  +-------------+
                    /    |    \
                   v     v     v
              Replica Replica Replica
```

通常部署**多个哨兵**（奇数个便于投票），避免单个哨兵自己误判。客户端实际连接 Redis 数据节点时，常见做法是**通过哨兵发现当前主地址**，而不是写死一个 IP（具体接入方式属各语言客户端细节，本章只记原理）。

### 故障转移流程（概念步骤）

1. **主观下线**：某个哨兵探测主超时，认为主可能挂了（主观）。
2. **客观下线**：足够多哨兵同意，确认主真的不可用（客观）。
3. **选举领头哨兵**：由哨兵之间协商选出一个来执行切换。
4. **选新主**：从现有从节点里按规则（偏移量、优先级等）挑一个提升为主。
5. **改复制关系**：其余从节点改为复制新主；旧主恢复后通常也会被降级为从，避免脑裂期间双写（细节由实现与配置保证，入门只需理解“**只有一个对外写入主**”这一目标）。

```
  故障前:  Client --> Master <-- Replicas
  故障后:  某 Replica 提升为 New Master，其它 Replica 跟新主，Client 通过 Sentinel 得知新主地址
```

---

## 10.4 集群模式（Cluster）

### 要解决什么问题？

主从 + 哨兵主要解决 **高可用** 和 **读扩展**，但**整份数据仍在一份逻辑数据集里**（主持有全量）。当**单主内存放不下全量数据**时，需要把数据**拆到多台机器**上，这就是 **Redis Cluster（集群）** 要解决的：**水平分片、分散容量与写压力**。

### 数据分片：16384 个哈希槽

Cluster 将键空间逻辑上切成 **16384 个槽（slot）**。每个键通过 **CRC16(key) mod 16384** 算出一个槽号（简化理解即可），每个**主节点**负责其中一部分槽；数据按槽分布在不同节点上。

```
        槽 0 - 5460        槽 5461 - 10922      槽 10923 - 16383
       +----------------+----------------+----------------+
       |  Master A      |  Master B      |  Master C      |
       |  (主 + 可选从)  |  (主 + 可选从)  |  (主 + 可选从)  |
       +----------------+----------------+----------------+
                 \               |               /
                  \              |              /
                   v             v             v
                 整体对外是一个 Cluster，客户端根据 key 算槽并路由到对应节点
```

每个主可以带**从节点**做高可用；主挂了时，集群会尝试由对应从**接管槽**（故障转移思想与哨兵类似，但是在 Cluster 协议内完成）。

### 架构 ASCII 图（三主三从示意）

```
                         Client
                            |
              +-------------+-------------+
              |  Cluster-aware 客户端      |
              |  或 代理层（视架构而定）    |
              +-------------+-------------+
                    /       |       \
                   v        v        v
             +---------+ +---------+ +---------+
             | M1 + R1 | | M2 + R2 | | M3 + R3 |
             +---------+ +---------+ +---------+
               槽区间1     槽区间2     槽区间3

  M = Master  R = Replica（从）
```

节点之间通过 **Gossip** 等机制交换状态，维护集群拓扑；初学者知道“**去中心化、多主分片**”即可。

### 集群模式下的常见限制（概念）

因为键落在不同节点上，部分操作会受限（与单机或单主多从不同）：

| 现象 | 原因（入门说法） |
|------|------------------|
| 多键操作可能报错或需同槽 | 例如部分命令要求多个 key 在同一槽；可用 **hash tag** `{...}` 让相关 key 落同槽（属于使用技巧，本章只点名） |
| 事务、Lua 若跨槽 | 同样受槽分布约束 |
| 复杂度与客户端 | 客户端要能处理 **MOVED / ASK** 重定向（或配合代理），才能找对节点 |

**记住一句话**：Cluster 用分片换来容量与吞吐，**跨槽多键原子操作**不如单机自由。

---

## 10.5 三种部署模式的选择建议

下面从**入门选型**角度做对比，便于和面试官或同事沟通“我们为什么用这种架构”。

| 对比项 | 主从复制 | 主从 + 哨兵 | Redis Cluster |
|--------|-----------|-------------|----------------|
| **核心目的** | 备份、读写分离、分担读 | 在主从基础上 **自动故障转移** | **分片**，突破单机内存，分散写与容量 |
| **数据副本** | 一主多从 | 同左 | 每片有自己的主从 |
| **主故障** | 需人工切换（纯主从） | 哨兵自动选主、改拓扑 | 集群内对槽做主从切换 |
| **客户端复杂度** | 相对简单（可自己拆读写） | 需配合 Sentinel 发现主 | 需 Cluster 客户端或代理 |
| **典型场景** | 读多写少、可接受短时人工介入 | **生产常见**：要高可用又未分片 | 数据量大、单机装不下或单主写瓶颈 |

**简要建议**：

- 数据能装进**一台主**的内存、主要怕**主挂**：**主从 + 哨兵** 是最常被提到的组合。
- 数据量或写压力需要**多台机器分担全量数据集**：考虑 **Cluster**。
- 仅学习与测试：**单机** 足够；理解本章有助于你阅读公司架构图。

---

## 本章小结

| 小节 | 关键 takeaway |
|------|----------------|
| 10.1 多节点 | 单机有 **单点故障、容量、读压力** 三类动机 |
| 10.2 主从 | **全量 + 增量** 复制；`REPLICAOF`/`SLAVEOF`；读写分离与**复制延迟**意识 |
| 10.3 哨兵 | **监控、通知、自动故障转移**；多哨兵投票；客户端通过哨兵感知当前主 |
| 10.4 集群 | **16384 槽** 分片；扩容与容量；**跨槽** 对多键/事务/Lua 的限制 |
| 10.5 选型 | 高可用未分片偏 **哨兵 + 主从**；大数据集偏 **Cluster** |

---

## 下一章预告

**第十一章：在项目中使用 Redis** 将把前面学过的数据类型、过期、持久化以及本章的多节点概念，收束到**真实项目**里：如何选型键设计、如何避免常见坑、如何与应用程序配合（连接、序列化、缓存与数据库一致性等入门话题）。你将从“会用命令”过渡到“能在工程里负责任地使用 Redis”。

---

# 第十一章 在项目中使用 Redis

前面章节主要用 **redis-cli** 或桌面工具操作 Redis。实际开发里，应用会通过各语言的客户端库连接 Redis，完成缓存、会话、计数等任务。本章用三种常见技术栈给出**最小可运行**的「连接 → 读写」示例，并汇总跨语言的通用注意点。

> **前置条件**：本机或远程已启动 Redis（默认 `127.0.0.1:6379`），且防火墙/安全组允许访问。

---

## 11.1 Java —— Spring Boot 整合 Redis

### 依赖引入

在 `pom.xml` 中加入（版本由 Spring Boot 的 BOM 管理，一般无需手写版本号）：

```xml
<dependency>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-data-redis</artifactId>
</dependency>
```

### application.yml 配置

```yaml
spring:
  data:
    redis:
      host: 127.0.0.1
      port: 6379
      # password: your-password   # 有密码时取消注释
      database: 0
      timeout: 2000ms
```

### RedisTemplate 基本用法

Spring 会注入 `RedisTemplate<String, Object>`（或 `StringRedisTemplate` 专管字符串）。常用 API：

| 方法 | 含义 |
|------|------|
| `opsForValue()` | 字符串 / 简单对象（常用缓存） |
| `opsForHash()` | Hash |
| `opsForList()` | List |
| `opsForSet()` | Set |
| `opsForZSet()` | 有序集合 |

### 示例：缓存用户信息

```java
@Service
public class UserCacheService {

    private final RedisTemplate<String, Object> redisTemplate;

    public UserCacheService(RedisTemplate<String, Object> redisTemplate) {
        this.redisTemplate = redisTemplate;
    }

    private static final String KEY_USER = "app:user:%d";

    public void cacheUser(Long id, String json) {
        redisTemplate.opsForValue().set(String.format(KEY_USER, id), json, 10, TimeUnit.MINUTES);
    }

    public String getUser(Long id) {
        Object v = redisTemplate.opsForValue().get(String.format(KEY_USER, id));
        return v == null ? null : v.toString();
    }
}
```

> 若希望 **Value 全是 String**，可改用 `StringRedisTemplate`，省去自定义序列化的心智负担。

---

## 11.2 Python —— redis-py 快速上手

### 安装

```bash
pip install redis
```

### 连接与基本操作

```python
import redis

r = redis.Redis(host="127.0.0.1", port=6379, db=0, decode_responses=True)

r.set("app:demo:name", "alice", ex=60)
print(r.get("app:demo:name"))

r.hset("app:demo:user:1", mapping={"name": "bob", "age": "20"})
print(r.hgetall("app:demo:user:1"))
```

`decode_responses=True` 表示返回 **str**；若要与二进制协议或自定义编码配合，可设为 `False`。

### 连接池

高并发下应复用连接，避免每次请求新建 TCP 连接：

```python
import redis

pool = redis.ConnectionPool(host="127.0.0.1", port=6379, db=0, max_connections=50, decode_responses=True)
r = redis.Redis(connection_pool=pool)

r.set("app:pool:test", "ok")
```

---

## 11.3 Node.js —— ioredis 基本用法

### 安装

```bash
npm install ioredis
```

### 连接与基本操作

```javascript
const Redis = require("ioredis");

const redis = new Redis({
  host: "127.0.0.1",
  port: 6379,
  db: 0,
  // password: "your-password",
  lazyConnect: false,
});

async function main() {
  await redis.set("app:demo:counter", "1", "EX", 60);
  const v = await redis.get("app:demo:counter");
  console.log(v);

  await redis.hset("app:demo:user:1", "name", "carol");
  const h = await redis.hgetall("app:demo:user:1");
  console.log(h);

  redis.disconnect();
}

main().catch(console.error);
```

ioredis 内置**连接池式**的复用（单实例多命令共享连接），一般一个进程保持一个 `Redis` 实例即可。

---

## 11.4 通用注意事项

### 连接池配置

| 场景 | 建议 |
|------|------|
| Web 多线程 / 多协程 | 使用客户端提供的 Pool，限制 `max_connections`，避免打满 Redis `maxclients` |
| 短时脚本 | 可单连接，但要注意关闭或复用 |
| 云 Redis | 按厂商文档设置超时、TLS、集群模式（如 Redis Cluster 需集群客户端） |

### 序列化：JSON vs 二进制

| 方式 | 优点 | 缺点 |
|------|------|------|
| JSON 字符串 | 可读、跨语言、易调试 | 体积偏大，类型需约定 |
| 二进制（如 MessagePack、JDK 序列化） | 体积小、速度快 | 调试不便，跨语言需统一协议 |

**建议**：对外缓存、多语言服务优先 **JSON + UTF-8**；内部极致性能场景再考虑二进制。

### Key 命名规范在代码中的落地

- 使用**常量或格式化模板**，避免魔法字符串散落各处，例如：`app:user:%s`、`app:session:%s`。
- 统一**前缀**（如 `app:`）便于按模式运维与隔离环境（测试/生产可用不同前缀或不同 `database` 索引，但集群模式下多 DB 不可用，需用前缀区分）。

### 异常处理与超时设置

- 为连接、读写设置**合理超时**，避免线程/协程被慢 Redis 拖死。
- **缓存应允许失败**：Redis 不可用时，可降级查数据库或直接报错（按业务定），不要假设 Redis 永远可用。
- 生产环境记录失败原因（超时、连接拒绝、OOM 等），便于与监控告警联动。

---

## 本章小结

| 小节 | 要点 |
|------|------|
| 11.1 Spring Boot | `spring-boot-starter-data-redis` + `application.yml`；`RedisTemplate` 的 `opsForValue` / `opsForHash` |
| 11.2 Python | `pip install redis`；`Redis` + `ConnectionPool`；`decode_responses` 与过期 `ex` |
| 11.3 Node.js | `ioredis` 单例连接；`set`/`get`/`hset`/`hgetall` 的 async 用法 |
| 11.4 通用 | 连接池、序列化策略、Key 模板化、超时与降级 |

完成本章后，你应能在三种栈里各自跑通**连接 Redis → 写入 → 读取**，并知道上线前要在配置与规范上补齐哪些坑。

---

## 下一章预告

**第十二章：总结与学习路线** 将回顾全书核心概念（数据结构、持久化、内存与淘汰、事务与管道、实战场景），并给出进阶方向（集群、哨兵、缓存设计模式、可观测性等）与推荐练习，帮助你把入门知识串成一条可持续深入的学习路径。

---

# 第十二章 总结与学习路线

恭喜你读到这里——从「Redis 是什么」到「项目里怎么用」，你已经走完这本入门教程的主线。本章用一张图把知识串起来，再给一张速查表方便日后回顾，最后列出几条进阶路线，让你知道**接下来往哪走**。

---

## 12.1 一张图回顾 Redis 全貌

下面用 ASCII 把全书核心串成一张「思维导图式」总览（不必死记结构，能顺着分支想起各章在讲什么即可）。

```
                        Redis 入门全貌
                              |
        +---------------------+---------------------+
        |                     |                     |
   【是什么】              【怎么用】              【怎么跑稳】
        |                     |                     |
   第1章 定位           第2章 安装/连接         第6章 持久化
   内存 K-V、场景       cli、Docker、工具        RDB / AOF / 混合
        |                     |                     |
        +----------+----------+----------+----------+
                   |                     |
              【数据与 Key】        【业务与中间件能力】
                   |                     |
        +----------+----------+   +------+------+
        |          |          |   |             |
    第3章       第4章      第5章  第7章        第8/9章
   String      Bitmap    命名/过期  缓存三问题   事务 MULTI
   Hash        HLL       TTL       分布式锁     Lua 原子
   List        Stream    淘汰策略  Session      Pub/Sub
   Set                                    限流
   ZSet
                   |                     |
                   +----------+----------+
                              |
                    【部署与工程化】
                              |
              +---------------+---------------+
              |               |               |
          第10章           第11章          第12章(本章)
       主从/哨兵/集群    各语言客户端      总结与路线
       复制与高可用      连接池/序列化     速查 / 进阶
```

**读图提示**：

- **左侧偏「数据模型」**：类型（第三、四章）+ Key 生命周期（第五章）是日常写命令的基础。
- **中间偏「典型用法」**：第七章的场景、第八章的原子性、第九章的广播，解决的是「业务里怎么用 Redis」。
- **右侧偏「可靠性」**：持久化（第六章）+ 部署架构（第十章）决定数据是否丢、服务是否断。
- **工程落地**：第十一章把前面能力接到真实项目里。

---

## 12.2 Redis 核心知识点速查表

下表按「知识点 → 一句话要点 → 对应章节」整理，便于复习和查缺补漏（覆盖全书 12 章主线）。

| 知识点 | 要点 | 对应章节 |
|--------|------|----------|
| Redis 定位 | 基于内存的键值数据库；常用作缓存、计数、排行榜等；与 MySQL 分工不同 | 第一章 |
| 安装与连接 | Linux/macOS/Windows（WSL、Docker）；`redis-cli`；可视化工具辅助调试 | 第二章 |
| String | `SET`/`GET`/`INCR`/`EXPIRE`；缓存、计数、简单锁思路 | 第三章 |
| Hash | `HSET`/`HGET`/`HGETALL`；存对象字段，避免大 JSON 字符串碎片化 | 第三章 |
| List | `LPUSH`/`RPOP`/`LRANGE`；队列、时间线；注意与 Stream 场景差异 | 第三章 |
| Set | `SADD`/`SINTER`；去重、标签、集合运算 | 第三章 |
| Sorted Set | `ZADD`/`ZRANGE`/`ZRANK`；排行榜、按分数排序 | 第三章 |
| Bitmap | 按位统计；签到、布尔标记类场景 | 第四章 |
| HyperLogLog | 近似基数统计；海量 UV 等「允许误差」场景 | 第四章 |
| Stream | 持久化消息流；消费者组；与 List/Pub/Sub 选型对比 | 第四章 |
| Key 命名 | 建议 `业务:对象:id` 等可读、可治理的规范 | 第五章 |
| 过期与删除 | `EXPIRE`/`TTL`；惰性 + 定期删除；理解「过期不等于立即删」 | 第五章 |
| 内存淘汰 | `maxmemory-policy`；缓存满时按策略丢数据，需结合业务接受度 | 第五章 |
| RDB | 快照；恢复快、可能丢一段数据；适合备份与容灾组合 | 第六章 |
| AOF | 追加日志；更持久、文件可变大；`appendfsync` 影响性能与安全 | 第六章 |
| RDB vs AOF | 常组合使用；Redis 4.0+ 可混合持久化折中 | 第六章 |
| 缓存穿透/击穿/雪崩 | 空值缓存、互斥重建、随机 TTL、多级缓存等组合拳 | 第七章 |
| 分布式锁 | `SET key value NX EX` 一类模式；注意续期、误删、可重入等工程细节 | 第七章 |
| Session 共享 | 多实例共享会话；序列化与过期要与框架配合 | 第七章 |
| 限流 | 滑动窗口、令牌桶等可用 Redis 实现；注意时钟与精度 | 第七章 |
| 事务 | `MULTI`/`EXEC`/`WATCH`；无传统回滚；错误处理与使用边界要清楚 | 第八章 |
| Lua | 服务端脚本保证多步命令原子性；减少往返、封装复杂逻辑 | 第八章 |
| Pub/Sub | `PUBLISH`/`SUBSCRIBE`；实时广播；订阅方离线不补消息 | 第九章 |
| 主从复制 | 全量 + 增量；读写分离基础；延迟与一致性要心里有数 | 第十章 |
| Sentinel | 监控与故障转移；高可用常见方案 | 第十章 |
| Cluster | 分片、槽位；水平扩展；客户端路由与运维复杂度上升 | 第十章 |
| 客户端（Java） | Spring Boot + Jedis/Lettuce/RedisTemplate；连接与序列化习惯影响性能 | 第十一章 |
| 客户端（Python） | `redis-py`；连接池、编码、管道 batch | 第十一章 |
| 客户端（Node.js） | `ioredis` 等；Promise/async 与集群模式配置 | 第十一章 |
| 工程注意点 | 连接池、超时、key 规范、大 key、监控指标——上线前 checklist | 第十一章 |
| 体系化回顾 | 用「数据 → 场景 → 可靠性 → 部署 → 工程」串起全书 | 第十二章（本章） |

---

## 12.3 进阶方向指引

入门阶段的任务是：**命令会用、场景能对上号、知道持久化与高可用的存在**。再往下，可以按兴趣选一条路深入；不必一次全啃，**先在生产或实验环境里用熟，再补理论**往往更稳。

### 1. 源码与原理：《Redis 设计与实现》

- **适合谁**：想搞懂「为什么这样设计」「主从/持久化内部怎么做」的读者。
- **怎么读**：对照你正在用的版本（2.x/3.x/6.x/7.x 有演进），以章节为单位，结合官方文档与 release note，避免死记过旧细节。
- **收获**：看 INFO、调参、排障时，脑子里有「数据结构与事件循环」的底图。

### 2. 云服务实践

| 平台 | 你能练到什么 |
|------|----------------|
| 阿里云 Redis | 高可用规格、备份恢复、监控告警、网络与安全策略与自建差异 |
| AWS ElastiCache | VPC、参数组、多 AZ、与应用部署联动 |

建议：用云厂商免费试用或最低规格实例，走一遍「创建实例 → 白名单/密码 → 客户端连接 → 备份恢复」，把第十一章的客户端配置迁到云上练一遍。

### 3. 高级话题（选学）

| 方向 | 说明 |
|------|------|
| **Redis Module** | 用 C 等扩展 Redis 能力（如自定义数据结构）；偏底层与运维编译环境 |
| **Redis Function（7.0+）** | 函数常驻、可同步复制；与 Lua 脚本并存，关注版本与迁移策略 |
| **客户端缓存（Tracking）** | 配合应用做就近缓存一致性；需理解失效通知与客户端实现 |

这些通常在你已熟练「缓存 + 集群 + 监控」之后再碰，性价比更高。

### 4. 性能调优与监控

| 手段 | 用途 |
|------|------|
| **`INFO`** | 内存、连接、复制、持久化、命令统计等总览；排障第一步 |
| **`SLOWLOG`** | 抓取慢命令；针对热点 key、大 value、复杂命令优化 |
| **`redis-benchmark`** | 压测基线；注意网络、单线程模型与命令混合比例，避免唯 QPS 论 |

调优原则简述：**先量再改**——用监控确认是 CPU、内存、网络还是持久化磁盘在瓶颈，再动配置或业务逻辑。

---

## 收束语

你现在已经具备：

- 一幅**脑中的全貌图**：Redis 在系统里扮演什么角色；
- 一套**命令与类型**的抓手：能读写、能选型；
- 对**持久化、事务、Pub/Sub、部署形态**的粗线条认知；
- 把 Redis **接进项目**时的基本工程意识。

接下来没有「唯一正确」的路线——可以深耕**缓存架构**与**一致性**，可以走**运维与高可用**，也可以啃**源码与存储引擎**。选一条和你当前工作最贴近的路，边用边学，就比停在教程末尾多走了一大步。

**入门到此告一段落；后面的故事，发生在你的项目与生产环境里。**

祝学习顺利。

---

# 附录

本文档以表格为主，便于速查；默认语境为单机 Redis 与常见部署场景。

---

## A. 常用命令速查表

### A.1 通用命令（KEY 操作）

| 命令 | 语法 | 说明 |
|------|------|------|
| DEL | `DEL key [key ...]` | 删除一个或多个键；返回删除的键数量 |
| EXISTS | `EXISTS key [key ...]` | 判断键是否存在；多键时返回存在的个数 |
| EXPIRE | `EXPIRE key seconds` | 为键设置生存时间（秒） |
| TTL | `TTL key` | 查看剩余过期时间（秒）；-1 永不过期，-2 不存在 |
| TYPE | `TYPE key` | 返回键的值类型（string / list / set / zset / hash 等） |
| RENAME | `RENAME key newkey` | 重命名键；`newkey` 已存在则覆盖 |
| KEYS | `KEYS pattern` | 按模式列出键（阻塞，生产慎用）；如 `KEYS user:*` |
| SCAN | `SCAN cursor [MATCH pattern] [COUNT hint]` | 游标迭代键空间，非阻塞；适合大库遍历 |

---

### A.2 String

| 命令 | 语法 | 说明 |
|------|------|------|
| SET | `SET key value [EX seconds\|PX ms] [NX\|XX]` | 设置字符串值；可带过期与 NX/XX 条件 |
| GET | `GET key` | 获取字符串值 |
| MSET | `MSET key value [key value ...]` | 批量设置多个键值（原子） |
| MGET | `MGET key [key ...]` | 批量获取多个键的值 |
| INCR | `INCR key` | 将整数值加 1；键不存在时从 0 开始 |
| DECR | `DECR key` | 将整数值减 1 |
| SETNX | `SETNX key value` | 仅当键不存在时设置（等价于 `SET key value NX`） |
| SETEX | `SETEX key seconds value` | 设置值并指定过期秒数 |

---

### A.3 Hash

| 命令 | 语法 | 说明 |
|------|------|------|
| HSET | `HSET key field value [field value ...]` | 设置哈希字段；Redis 4.0+ 支持多字段 |
| HGET | `HGET key field` | 获取哈希中某字段的值 |
| HMSET | `HMSET key field value [field value ...]` | 批量设置字段（老写法；新环境多用 HSET 多字段） |
| HGETALL | `HGETALL key` | 返回哈希全部字段与值 |
| HDEL | `HDEL key field [field ...]` | 删除一个或多个字段 |
| HEXISTS | `HEXISTS key field` | 判断字段是否存在 |
| HKEYS | `HKEYS key` | 返回哈希中所有字段名 |
| HVALS | `HVALS key` | 返回哈希中所有值 |

---

### A.4 List

| 命令 | 语法 | 说明 |
|------|------|------|
| LPUSH | `LPUSH key element [element ...]` | 从列表左侧压入元素 |
| RPUSH | `RPUSH key element [element ...]` | 从列表右侧压入元素 |
| LPOP | `LPOP key [count]` | 从左侧弹出元素 |
| RPOP | `RPOP key [count]` | 从右侧弹出元素 |
| LRANGE | `LRANGE key start stop` | 按索引范围取子列表（含两端；0 -1 表示全部） |
| LLEN | `LLEN key` | 列表长度 |
| LINDEX | `LINDEX key index` | 按索引取单个元素 |
| BRPOP | `BRPOP key [key ...] timeout` | 阻塞式右侧弹出；可作简单队列消费 |

---

### A.5 Set

| 命令 | 语法 | 说明 |
|------|------|------|
| SADD | `SADD key member [member ...]` | 向集合添加成员 |
| SMEMBERS | `SMEMBERS key` | 返回集合全部成员 |
| SISMEMBER | `SISMEMBER key member` | 判断成员是否在集合中 |
| SCARD | `SCARD key` | 集合元素个数 |
| SINTER | `SINTER key [key ...]` | 多个集合的交集 |
| SUNION | `SUNION key [key ...]` | 多个集合的并集 |
| SDIFF | `SDIFF key [key ...]` | 第一个集合相对其余集合的差集 |
| SREM | `SREM key member [member ...]` | 从集合移除成员 |

---

### A.6 Sorted Set（有序集合）

| 命令 | 语法 | 说明 |
|------|------|------|
| ZADD | `ZADD key [NX\|XX] [GT\|LT] [CH] score member [score member ...]` | 添加或更新成员及其分数 |
| ZRANGE | `ZRANGE key start stop [BYSCORE\|BYLEX] [REV] [LIMIT offset count] [WITHSCORES]` | 按排名范围取成员（新版常用子选项较多） |
| ZREVRANGE | `ZREVRANGE key start stop [WITHSCORES]` | 按排名倒序取范围（老接口；新环境可用 ZRANGE … REV） |
| ZRANK | `ZRANK key member` | 成员按分数升序的排名（从 0 起） |
| ZSCORE | `ZSCORE key member` | 获取成员的分数 |
| ZCARD | `ZCARD key` | 有序集合成员数量 |
| ZRANGEBYSCORE | `ZRANGEBYSCORE key min max [WITHSCORES] [LIMIT offset count]` | 按分数区间取成员 |
| ZREM | `ZREM key member [member ...]` | 移除一个或多个成员 |

---

### A.7 服务器与管理

| 命令 | 语法 | 说明 |
|------|------|------|
| INFO | `INFO [section]` | 查看服务器信息与统计（如 `memory`、`replication`） |
| DBSIZE | `DBSIZE` | 当前库中的键数量 |
| FLUSHDB | `FLUSHDB [ASYNC\|SYNC]` | 清空当前数据库（危险） |
| FLUSHALL | `FLUSHALL [ASYNC\|SYNC]` | 清空所有数据库（危险） |
| CONFIG GET | `CONFIG GET parameter` | 读取运行配置（支持通配） |
| CONFIG SET | `CONFIG SET parameter value` | 运行时修改部分配置（重启可能丢失，视项而定） |
| SLOWLOG | `SLOWLOG subcommand [argument]` | 慢查询日志；如 `SLOWLOG GET 10` |

---

## B. redis.conf 关键配置项说明

下列「默认值」以官方发行版常见 `redis.conf` 为准；不同安装包或 Docker 镜像可能略有差异，以 `CONFIG GET` 或实际文件为准。

| 配置项 | 默认值（常见） | 说明 |
|--------|----------------|------|
| bind | `127.0.0.1 -::1` | 监听的网卡地址；仅本机可连时较安全；对外服务需改为相应 IP 或 `0.0.0.0`（须配合防火墙与密码） |
| port | `6379` | TCP 监听端口 |
| requirepass | 空（无密码） | 客户端 AUTH 所需密码；生产强烈建议启用 |
| maxmemory | `0` | 最大可用内存；`0` 表示不限制（受系统内存约束） |
| maxmemory-policy | `noeviction` | 内存达上限时的策略：如 `allkeys-lru`、`volatile-lru`、`allkeys-random`、`volatile-ttl`、`noeviction` 等 |
| save | 多条 RDB 条件 | 如 `save 900 1` 表示 900 秒内至少 1 个键变化则快照；`save ""` 可关闭 RDB |
| appendonly | `no` | 是否开启 AOF 持久化 |
| appendfsync | `everysec` | AOF 刷盘策略：`always`（最安全最慢）、`everysec`（折中）、`no`（交操作系统） |
| aof-use-rdb-preamble | `yes`（新版常见） | AOF 重写时是否使用 RDB 作为前缀，加快恢复与压缩 |
| timeout | `0` | 客户端空闲多少秒关闭连接；`0` 表示不超时 |
| tcp-keepalive | `300`（版本间可能不同） | TCP keepalive 间隔（秒），用于检测死连接 |
| databases | `16` | 逻辑库个数（`SELECT 0`～`SELECT N-1`） |
| replicaof | 无（主节点） | 从节点配置：`replicaof <masterip> <masterport>`；旧版为 `slaveof` |
| masterauth | 空 | 从节点连接主节点时的认证密码（主节点若设置了 requirepass） |
| protected-mode | `yes` | 保护模式：无密码且 bind 非本机时拒绝外部写等，降低误暴露风险 |

**Sentinel 说明**：`sentinel monitor` 等并非写在 `redis.conf` 中，而在 **sentinel.conf**（或启动参数）里配置，例如：`sentinel monitor <master-name> <ip> <port> <quorum>`，用于监控主节点、故障转移。主从复制本身用节点上的 `replicaof` / `replica-read-only` 等项。

---

## C. 推荐学习资源

| 类型 | 名称 / 地址 | 说明 |
|------|-------------|------|
| 官方文档 | [Redis 官方文档](https://redis.io/docs/) | 命令参考、持久化、集群、模块等一手资料；英文为主，更新及时 |
| 官方交互教程 | [Try Redis（try.redis.io）](https://try.redis.io/) | 浏览器内练习基础命令，适合入门热身 |
| 书籍 | 《Redis 设计与实现》（黄健宏） | 偏内部实现：数据结构、持久化、复制等，适合想深入原理的读者 |
| 书籍 | 《Redis 实战》（Josiah L. Carlson） | 偏应用模式：缓存、任务队列、搜索等场景（中文版为译著） |
| 博客 / 教程 | 搜「Redis 官方文档」+ 具体主题（如 persistence、cluster） | 结合版本号阅读；避免只看过时 3.x 文章处理 7.x 行为 |
| 源码与发行说明 | [Redis GitHub](https://github.com/redis/redis) | 发行说明（Release notes）对行为变更有权威说明 |

---

*文档版本说明：命令子选项随 Redis 主版本可能增减，请以当前实例 `COMMAND DOCS <cmd>` 或官方文档为准。*
