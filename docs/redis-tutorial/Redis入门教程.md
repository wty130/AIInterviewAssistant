# Redis 入门教程

> 目标：用最短的时间建立对 Redis 的整体认知，掌握核心功能与典型使用场景。

---


> 目标：用最短的时间建立对 Redis 的整体认知，掌握核心功能与典型使用场景。

## 1.1 一句话理解 Redis：基于内存的键值数据库

Redis 是一个基于内存的键值数据库，常用于高性能读写、缓存和轻量级数据结构服务。

## 1.2 Redis 能解决什么问题

Redis 常见用途包括：

- 缓存热点数据
- 保存会话信息
- 构建排行榜
- 实现轻量级消息队列
- 计数、限流、分布式锁等高频读写场景

## 1.3 Redis vs MySQL：什么时候该用 Redis

Redis 更适合高频、低延迟、结构相对简单的数据访问场景。MySQL 更适合事务强一致、复杂查询、关系建模和长期持久化场景。

## 1.4 Redis 的整体架构概览

Redis 的核心架构特点包括：

- 单线程事件循环模型
- 数据主要保存在内存中
- 支持 RDB、AOF 等持久化机制
- 通过多种数据结构支持不同业务场景

---

## 2.1 Linux / macOS 安装

Linux 和 macOS 可以通过源码编译或包管理器安装 Redis。

常见方式：

- 使用源码编译安装
- 使用系统包管理器安装
- 使用 Homebrew、apt、yum 等工具安装

## 2.2 Windows 安装

Windows 推荐通过以下方式使用 Redis：

- WSL
- Docker

## 2.3 Docker 一键启动

Docker 是本地快速启动 Redis 的推荐方式，适合学习、测试和轻量开发环境。

## 2.4 连接 Redis：redis-cli 基本操作

Redis 安装启动后，可以使用 `redis-cli` 连接 Redis 服务并执行基础命令。

常见操作包括：

- 连接 Redis 服务
- 执行 `PING` 检查连通性
- 使用 `SET` 和 `GET` 读写键值

## 2.5 可视化工具推荐

常见 Redis 可视化工具：

- RedisInsight
- Another Redis Desktop Manager

---

> 这是 Redis 的核心，每种类型按「是什么 -> 常用命令 -> 典型场景」理解。

## 3.1 String（字符串）

常用命令：

- `SET`
- `GET`
- `INCR`
- `EXPIRE`

典型场景：

- 缓存
- 计数器
- 分布式锁

## 3.2 Hash（哈希）

常用命令：

- `HSET`
- `HGET`
- `HGETALL`

典型场景：

- 存储对象
- 用户信息
- 商品详情

## 3.3 List（列表）

常用命令：

- `LPUSH`
- `RPUSH`
- `LPOP`
- `LRANGE`

典型场景：

- 消息队列
- 最新动态列表

## 3.4 Set（集合）

常用命令：

- `SADD`
- `SMEMBERS`
- `SINTER`
- `SUNION`

典型场景：

- 标签系统
- 共同好友
- 去重

## 3.5 Sorted Set（有序集合）

常用命令：

- `ZADD`
- `ZRANGE`
- `ZRANK`
- `ZSCORE`

典型场景：

- 排行榜
- 延迟队列

---

> 本章内容以了解为主。

## 4.1 Bitmap

Bitmap 适合处理位级别统计问题。

典型场景：

- 签到统计
- 活跃用户统计
- 布隆过滤器基础

## 4.2 HyperLogLog

HyperLogLog 适合做海量数据的基数统计。

典型场景：

- UV 统计
- 大规模去重计数

## 4.3 Stream

Stream 是 Redis 原生消息队列能力。

典型场景：

- 消息流
- 消费组
- 事件日志
- 简单异步任务队列

---

## 5.1 Key 的命名规范

推荐使用结构化命名方式：

```text
业务:对象:id
```

示例：

```text
user:profile:1001
order:detail:202607060001
article:views:9527
```

## 5.2 EXPIRE / TTL / PERSIST：给 Key 设置生命周期

常用命令：

- `EXPIRE`：设置过期时间
- `TTL`：查看剩余过期时间
- `PERSIST`：移除过期时间

## 5.3 过期删除策略

Redis 的过期删除主要包括：

- 惰性删除
- 定期删除

惰性删除是在访问 Key 时检查是否过期。定期删除是 Redis 周期性扫描并清理部分过期 Key。

## 5.4 内存淘汰策略概览

当 Redis 达到 `maxmemory` 限制时，会根据 `maxmemory-policy` 选择淘汰策略。

常见策略包括：

- 不淘汰，直接报错
- 按 LRU 淘汰
- 按 LFU 淘汰
- 随机淘汰
- 优先淘汰设置了过期时间的 Key

---

## 6.1 RDB 快照：定时拍照

RDB 是 Redis 的快照持久化方式，会在特定时间点保存数据集。

特点：

- 文件紧凑
- 适合备份和恢复
- 可能丢失最近一次快照后的数据

## 6.2 AOF 日志：逐条记录

AOF 会记录 Redis 写命令，通过重放日志恢复数据。

特点：

- 数据安全性通常高于 RDB
- 文件可能更大
- 可以配置不同刷盘策略

## 6.3 RDB vs AOF 对比与选择建议

RDB 更适合备份和快速恢复。AOF 更适合对数据丢失更敏感的场景。

实际生产中可以根据业务要求选择：

- 只用 RDB
- 只用 AOF
- RDB 和 AOF 同时开启

## 6.4 混合持久化

Redis 4.0+ 支持混合持久化，将 RDB 快照和 AOF 增量日志结合起来，以兼顾恢复速度和数据安全。

---

## 7.1 缓存穿透、缓存击穿、缓存雪崩

Redis 缓存场景中有三类经典问题：

- 缓存穿透
- 缓存击穿
- 缓存雪崩

解决思路包括：

- 缓存空值
- 使用布隆过滤器
- 热点 Key 加互斥锁
- 给过期时间增加随机抖动
- 多级缓存和限流降级

## 7.2 分布式锁

Redis 可以通过 `SETNX + EXPIRE` 或 `SET key value NX EX seconds` 实现分布式锁。

关键点：

- 加锁和设置过期时间应保证原子性
- 解锁时应校验锁的持有者
- 复杂场景需要考虑续期和异常释放

## 7.3 Session 共享

Redis 常用于多个应用实例之间共享 Session。

适合场景：

- 多实例 Web 应用
- 登录态共享
- 网关和服务之间共享用户状态

## 7.4 接口限流

Redis 可用于实现接口限流。

常见方式：

- 固定窗口
- 滑动窗口
- 令牌桶

其中滑动窗口更适合精细控制单位时间内的请求量。

---

## 8.1 MULTI / EXEC / WATCH：Redis 事务基础

Redis 事务常用命令：

- `MULTI`
- `EXEC`
- `WATCH`

`MULTI` 用于开启事务，`EXEC` 用于执行事务队列，`WATCH` 用于乐观锁监控 Key。

## 8.2 Redis 事务不是 MySQL 事务

Redis 事务与 MySQL 事务不同。

重要区别：

- Redis 事务不支持传统意义上的回滚
- 命令会按顺序执行
- 更适合保证一组命令的顺序性，而不是复杂事务一致性

## 8.3 Lua 脚本：原子性操作的正确姿势

Lua 脚本可以在 Redis 内部原子执行一段逻辑。

适合场景：

- 分布式锁释放
- 库存扣减
- 限流判断
- 多个命令组合成一个原子操作

---

## 9.1 PUBLISH / SUBSCRIBE 基本用法

Redis Pub/Sub 常用命令：

- `PUBLISH`
- `SUBSCRIBE`

发布者向频道发送消息，订阅者监听频道并接收消息。

## 9.2 适用场景与局限性

适用场景：

- 简单广播
- 轻量通知
- 实时消息分发

局限性：

- 消息不会持久化
- 订阅者离线时可能丢消息
- 不适合需要可靠投递的核心业务消息

## 9.3 与 Stream 的对比

Pub/Sub 更轻量，适合实时广播。Stream 更适合消息队列场景，支持消息持久化、消费组和更可靠的消费管理。

---

## 10.1 主从复制原理

Redis 主从复制用于将主节点数据同步到从节点。

复制方式包括：

- 全量同步
- 增量同步

主从复制常用于读扩展、数据冗余和高可用架构基础。

## 10.2 哨兵模式 Sentinel

Sentinel 用于 Redis 自动故障转移。

核心能力：

- 监控主从节点
- 发现主节点故障
- 自动选举新的主节点
- 通知客户端更新连接目标

## 10.3 集群模式 Cluster

Redis Cluster 用于数据分片和横向扩展。

核心概念：

- 数据按槽位分布
- 多个主节点分片存储数据
- 每个主节点可以有从节点

## 10.4 三种部署模式的选择建议

常见部署模式：

- 单机模式：适合学习、测试和简单场景
- 主从 + Sentinel：适合高可用但数据规模不大的场景
- Cluster：适合数据规模较大、需要分片扩展的场景

---

## 11.1 Java：Spring Boot + Jedis / Lettuce / RedisTemplate

Java 项目中常见 Redis 客户端和封装包括：

- Jedis
- Lettuce
- RedisTemplate

Spring Boot 项目通常通过配置 Redis 连接信息后使用 RedisTemplate 或 Spring Cache 集成 Redis。

## 11.2 Python：redis-py 快速上手

Python 项目常用 `redis-py` 连接 Redis。

常见操作：

- 创建连接客户端
- 执行字符串读写
- 操作 Hash、List、Set 等数据结构

## 11.3 Node.js：ioredis 基本用法

Node.js 项目常用 `ioredis` 连接 Redis。

典型用途：

- 缓存
- 队列
- 分布式锁
- 限流

## 11.4 连接池与序列化注意事项

项目中使用 Redis 时需要关注：

- 连接池配置
- 超时设置
- Key 命名规范
- JSON 序列化和反序列化
- 大对象存储风险
- 缓存穿透、击穿和雪崩防护

---

## 12.1 一张图回顾 Redis 全貌

可以从以下维度回顾 Redis：

- 基础定位：内存键值数据库
- 核心数据类型：String、Hash、List、Set、Sorted Set
- 进阶数据类型：Bitmap、HyperLogLog、Stream
- 关键机制：过期策略、内存淘汰、持久化
- 典型场景：缓存、限流、分布式锁、排行榜、消息队列
- 高可用：主从复制、Sentinel、Cluster

## 12.2 Redis 核心知识点速查表

核心知识点包括：

- 常用命令
- 数据结构适用场景
- 过期时间和淘汰策略
- RDB 与 AOF
- 缓存三大问题
- 分布式锁实现注意事项
- Pub/Sub 与 Stream 的区别

## 12.3 进阶方向指引

Redis 进阶学习方向：

- 源码阅读
- Redis 设计与实现
- 云服务实践
- 高可用和集群运维
- 性能调优
- 与业务系统的工程化集成

---
