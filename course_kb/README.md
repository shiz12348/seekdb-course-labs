# 题目二：基于 SeekDB 的智能课程管理与学习知识库系统

面向师生的课程管理 + 教学资料管理 + RAG 问答平台。业务数据（账号、课程、选课、资料、分块、问答记录）存 MySQL 8.0，语义检索存 SeekDB，两库通过 `chunks.id` 一一关联。

## 一、目录结构

```
course_kb/
├── app.py                 Flask 主程序：路由、登录态、权限、业务逻辑、异常处理
├── db.py                  MySQL 连接 / 事务上下文 / 建表
├── rag.py                 文本抽取、切块、BGE 向量化、SeekDB 读写、检索与答案生成
├── schema.sql             6 张业务表 + 外键 + 索引
├── seed.py                演示数据（账号/课程/选课/资料）与向量初始化
├── check_consistency.py   两库一致性自检（选课人数、分块数、向量条目）
├── requirements.txt
├── run.sh                 建表 + 灌数据 + 启动
├── templates/             登录、注册、课程列表、课程详情、问答、统计、个人信息
├── static/style.css
└── uploads/               上传的原始文件（按课程分目录）
```

## 二、环境要求

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | 3.11+（实测 3.12） | |
| MySQL | 8.0 | 业务库，`utf8mb4` |
| SeekDB | pyseekdb 1.4.0.post1 | 嵌入式模式，**数据目录必须放本地磁盘** |
| 向量模型 | bge-small-zh-v1.5（512 维） | 与实验 1 同一模型，CPU 即可 |

## 三、快速开始（Ubuntu 24.04 虚拟机）

```bash
# 1) 装 MySQL 并建库建账号（Ubuntu 上 root 默认走 auth_socket，建议单独建业务账号）
sudo apt install -y mysql-server
sudo mysql -e "CREATE DATABASE IF NOT EXISTS course_kb DEFAULT CHARSET utf8mb4;
               CREATE USER IF NOT EXISTS 'seekdb'@'localhost' IDENTIFIED BY 'Seekdb@2026';
               GRANT ALL PRIVILEGES ON course_kb.* TO 'seekdb'@'localhost';
               FLUSH PRIVILEGES;"

# 2) Python 依赖
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # 无 GPU 时先装 CPU 版 torch：
# pip install torch --index-url https://download.pytorch.org/whl/cpu
# pip install -r requirements.txt

# 3) 模型：指向实验 1 已下载的 bge-small-zh-v1.5 目录
export EMBED_MODEL=~/seekdb-labs/models/bge-small-zh-v1.5

# 4) 数据库连接与向量库目录（数据目录必须是本地盘，/tmp 可以，网络盘/共享文件夹不行）
export MYSQL_USER=seekdb MYSQL_PASSWORD='Seekdb@2026' MYSQL_DB=course_kb
export SEEKDB_PATH=/tmp/seekdb_course_kb

# 5) 建表 → 灌演示数据（首次会加载模型、建向量索引）→ 启动
bash run.sh
# 浏览器打开 http://127.0.0.1:5000
```

可选：配置大模型后问答由模型生成，不配则自动降级为检索片段摘要。把 `course_kb/.env.example` 复制成 `course_kb/.env` 填 Key 即可（`config.py` 启动时自动读取，`os.environ` 已存在的值优先）：

```bash
cp .env.example .env     # 然后编辑 .env
```

```ini
# 智谱 GLM-4-Flash（免费档，手机号注册即可，国内直连）
DEEPSEEK_API_KEY=你的Key
DEEPSEEK_BASE_URL=https://open.bigmodel.cn/api/paas/v4
DEEPSEEK_MODEL=glm-4-flash
# 可选：主模型 429 限流时自动切换的备用免费模型
DEEPSEEK_FALLBACK_MODELS=glm-4-flash-250414,glm-4-air
```

也支持 DeepSeek 官方（`https://api.deepseek.com` + `deepseek-chat`）和硅基流动（`https://api.siliconflow.cn/v1` + `Qwen/Qwen2.5-7B-Instruct`）。**`.env` 已在 `.gitignore` 里，不要把 Key 写进 `config.py` 或任何会提交的文件**；换成上述任一服务都不需要改代码，接口走的是 OpenAI 兼容的 `/chat/completions`。智谱平台若 `glm-4.7-flash` 返回 HTTP 429（code 1305 访问量过大），改用 `glm-4-flash` 即可；代码在 429 时也会自动回退到 `DEEPSEEK_FALLBACK_MODELS` 中的模型。

### 测试账号（密码统一 `123456`）

| 角色 | 账号 | 姓名 | 说明 |
|---|---|---|---|
| 教师 | `t_zhang` | 张启明 | 数据库系统 DB201 授课教师 |
| 教师 | `t_li` | 李文博 | 操作系统 OS202 授课教师（用于验证跨教师越权） |
| 学生 | `s_zhangtf` | 张添富 | 选了 DB201、OS202，有一份私有笔记 |
| 学生 | `s_yuzy` | 于振尧 | 选了 DB201 |
| 学生 | `s_yuanbw` | 苑博为 | 选了 DB201 |
| 学生 | `s_linxy` | 林小雨 | 选了 DB201，有一份私有笔记（用于验证学生间隔离） |

## 四、需求对照

| 题目要求 | 实现位置 |
|---|---|
| 至少 3 张有业务关联的表、自写建表 SQL | `schema.sql`：users / courses / enrollments / materials / chunks / qa_logs，外键 + 唯一约束 |
| 增删改查 | `app.py`：教师新建/编辑/删除课程、课程浏览、选课/退课、资料上传/删除、个人信息修改、问答记录 |
| 课程管理 | 教师可以新建课程、编辑课程信息、删除无人选修的课程；课程号唯一，容量不能小于当前在修人数；删除课程时同步清理资料、分块和 SeekDB 向量 |
| 条件查询 | `/courses?q=...&status=...` 按课程号/名称/教师/学期和选课状态筛选；`/courses/<id>?q=...&file_type=...&visibility=...` 按资料标题/文件名、类型和可见性筛选 |
| 多表 JOIN | 课程列表（courses ⋈ users）、资料列表（materials ⋈ users）、统计页（courses ⋈ users ⋈ materials ⋈ chunks）、命中回查（chunks ⋈ materials ⋈ users） |
| 聚合统计 | `/stats`：`COUNT/SUM/AVG` + `GROUP BY` + `HAVING`（选课人数、剩余名额、资料与分块数量） |
| 索引设计 | `schema.sql` 中每个索引都对应一类查询，设计说明见下文第五节 |
| 事务保证一致性 | 选课/退课：`SELECT ... FOR UPDATE` 锁课程行 → 校验容量 → 写选课记录 → 更新 `enrolled_count`，同一事务；删资料：分块 + 资料元数据同事务删除，再删向量 |
| 可交互界面 | Flask + Jinja2：登录/注册、课程列表、课程表单（新建/编辑）、课程详情（资料管理）、问答、统计、个人信息 |
| 测试数据与运行方法 | `seed.py` 一键生成 6 个账号、2 门课、5 份资料并建好索引；`run.sh` 一键启动 |
| 两类角色权限 | 教师：管理自己负责的课程（新建/编辑/删除）及本人上传的教学资料，检索范围是课程公开资料 + 本人资料；学生：只能看已选课程的公开资料 + 自己的资料；教师同样不检索学生私有资料 |
| 异常处理（服务端） | `BusinessError` 统一捕获：重复选课、容量不足、未选课访问（403）、越权删改（403）、文件类型/大小不合法、空文本、索引失败；`413/404/500` 统一错误页 |
| SeekDB 读取并关联业务数据 | 检索命中后用 `chunk_id` 回查 MySQL，补课程、资料标题、上传者、段落号再展示 |
| 检索结果展示结构化业务信息 | 问答页每个来源显示：《资料名》第 n 段 · 上传者 · 角色 · 相似度 · 原文 |
| 数据增删改后维护检索数据 | 上传即建索引；改可见性触发 `reindex_material` 重建向量元数据；删除资料同步 `collection.delete(where={"material_id": ...})`；`check_consistency.py` 可自查 |
| 私有数据遵守权限限制 | 权限条件直接下推到向量库 `where`（见第六节，教师与学生均只含公开资料 + 本人资料），回查业务库后再按同一规则做一次权限兜底 |

### 课程管理与条件查询

- 教师在课程列表页可以“新建课程”，进入课程详情页后可以“编辑课程”或“删除课程”。
- 课程创建和编辑会校验课程号唯一、名称/学期/容量非空且合法；编辑时容量不能小于当前在修人数。
- 删除课程前会检查在修学生人数，仍有在修学生时拒绝删除；删除后在 MySQL 事务中级联删除课程、选课、资料、分块和问答记录，并清理 SeekDB 向量与上传文件。
- 课程列表支持按课程号、名称、教师、学期关键词筛选；学生额外可按“已选/未选”筛选。课程详情页的资料列表支持按标题/文件名、文件类型和可见性筛选。所有过滤都在服务端的权限范围之上执行。

## 五、数据库设计要点

**表关系**：`users` ← `courses.teacher_id`；`users` + `courses` ← `enrollments`（`UNIQUE(course_id, student_id)` 防重复选课）；`materials` 关联 `courses` 与 `users.owner_id`；`chunks` 通过 `material_id` 级联删除；`qa_logs` 记录每次提问与命中片段，便于追溯越权引用。

**索引设计**（都对应实际查询，不是凑数）：

| 索引 | 支撑的查询 |
|---|---|
| `enrollments(student_id)` | 学生查"我的课程"、登录后课程列表里的选课状态子查询 |
| `enrollments(course_id, status)` | 统计课程在修人数、容量校验时的 `COUNT(*)` |
| `materials(course_id)` | 课程详情页按课程取资料 |
| `materials(visibility)` | 统计公开/私有资料数量 |
| `chunks(material_id)` | 按资料取分块、删除资料时级联清理 |
| `chunks(material_id, chunk_index)` 唯一 | 保证同一资料内段落号不重复，重复入库直接报错 |
| `qa_logs(user_id)` / `qa_logs(course_id)` | 问答历史与课程问答统计 |

**事务边界**：选课时先 `SELECT capacity, enrolled_count FROM courses WHERE id=? FOR UPDATE` 锁住课程行，避免两个学生同时抢最后一个名额；退课时用子查询重算 `enrolled_count` 保证与 `enrollments` 同步；`check_consistency.py` 会把两边再核对一遍。

## 六、权限是怎么做到"检索阶段就隔离"的

题目明确要求不能"先检索别人的私人资料、再靠提示词隐藏"，所以权限条件直接写进向量库的过滤条件：

```python
# 教师与学生统一：本课程公开资料 + 自己上传的资料
{"$and": [{"course_id": course_id},
          {"$or": [{"visibility": "public"}, {"owner_id": user_id}]}]}
```

`collection.query(..., where=...)` 在 HNSW 检索时就把候选集限定在自己有权限的片段上，其他学生的私有片段根本不会出现在结果里，课程教师也不会检索学生的私有笔记。命中之后再用 `chunk_id` 回查 MySQL，补齐资料标题、上传者、段落号，并做第二道校验（资料是否已删除、可见性是否已改、所有者是否正确），双保险。

资料管理接口也按上传者本人收敛：只有上传者能删除资料、调整可见性和重建索引；课程教师不能删除或修改学生的私有资料。

资料可见性变化时，`reindex_material()` 会先删该资料的旧向量、再按新的 `visibility` 重新写入；资料删除则在同一操作里 `delete(where={"material_id": id})`，因此不会出现"资料删了但还能被检索到"的情况。

## 七、验收演示脚本（约 6 分钟）

1. 用 `t_zhang` 登录 → 课程列表 → 进入"数据库系统"→ 上传一份 `.md/.txt/.docx` 课件（可见性选公开）→ 状态变为"已索引"。
2. 退出，用 `s_yuzy` 登录 → 进入同一课程 → 提问"结合老师的课件解释 BCNF 与 3NF 的区别"→ 回答下方列出引用来源（资料名 + 段落 + 上传者 + 相似度）。
3. 换成 `s_linxy` 再问一次 → 只能看到教师公开资料与她自己的笔记，看不到张添富的笔记。
4. 用 `t_zhang` 把刚才的资料改为"私有"→ 学生再问，该资料不再出现在来源中（检索可见性已同步）。
5. 学生 `s_newbie`（现场注册一个新账号）不选课直接访问课程页 → 403 提示"你不在该课程中"。
6. 打开两个浏览器会话同时选最后一门课 → 一个成功、一个提示“课程容量不足”；`python check_consistency.py` 显示数据一致。
7. 用 `t_zhang` 新建一门课程 → 编辑课程信息 → 删除该课程；再在学生端按关键词/选课状态筛选课程，在课程详情按资料关键词/类型/可见性筛选。

## 八、常见问题

- **`seekdb_open failed: code=-1`**：`SEEKDB_PATH` 指到了网络盘/共享文件夹，换成本地路径（如 `/tmp/seekdb_course_kb`）。
- **`Access denied for user`**：MySQL 账号密码与 `MYSQL_USER/MYSQL_PASSWORD` 不一致；Ubuntu 的 root 默认 `auth_socket`，请按第三节建业务账号。
- **首次启动很慢 / 卡在"上传成功"**：第一次加载 BGE 模型需要几十秒，属正常。
- **回答是"检索结果摘要"**：没配 `DEEPSEEK_API_KEY`，或调用失败自动降级，检索功能本身正常。
- **扫描版 PDF 无法索引**：没有文字层，需要先 OCR。
