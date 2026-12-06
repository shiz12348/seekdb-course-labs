"""初始化演示数据：教师/学生账号、课程、选课、示例资料，并建立向量索引。

用法：
    python seed.py            # 幂等初始化（已有数据则跳过）
    python seed.py --reset    # 清空业务表与向量库后重建
"""
import argparse
import os
import sys

from werkzeug.security import generate_password_hash

import db
import rag
from config import Config

TEACHER = [
    ("t_zhang", "张启明", "zhangqm@example.edu.cn"),
    ("t_li", "李文博", "liwb@example.edu.cn"),
]

STUDENTS = [
    ("s_zhangtf", "张添富", "202400130229"),
    ("s_yuzy", "于振尧", "202400130142"),
    ("s_yuanbw", "苑博为", "202400130078"),
    ("s_linxy", "林小雨", "202400130315"),  # 用于验证"不能访问其他学生私人资料"
]

COURSES = [
    ("DB201", "数据库系统", "t_zhang", "2026-2027-1", 60,
     "关系模型、SQL、函数依赖与范式、索引与查询优化、事务与并发控制。"),
    ("OS202", "操作系统", "t_li", "2026-2027-1", 50,
     "进程与线程、调度、内存管理、文件系统。"),
]

ENROLL = [
    ("s_zhangtf", ["DB201", "OS202"]),
    ("s_yuzy", ["DB201"]),
    ("s_yuanbw", ["DB201"]),
    ("s_linxy", ["DB201"]),
]

MATERIALS = [
    {
        "course": "DB201", "owner": "t_zhang", "title": "第5讲 函数依赖与范式（BCNF 与 3NF 的区别）",
        "visibility": "public", "filename": "lecture05_normalization.md",
        "text": """# 第5讲 函数依赖与范式

## 1. 函数依赖
设关系模式 R(U)，X、Y 是 U 的子集。若对 R 的任意两个元组，只要它们在 X 上取值相同，
就必然在 Y 上取值相同，则称 X 函数决定 Y，记作 X → Y。
完全函数依赖：X → Y 且不存在 X 的真子集 X' 使 X' → Y。
部分函数依赖：存在真子集也能决定 Y。
传递函数依赖：X → Y，Y → Z，且 Y 不决定 X，则 X → Z 是传递依赖。

## 2. 三范式的定义
1NF：每个属性都是不可再分的原子值。
2NF：满足 1NF，且每个非主属性都完全函数依赖于候选码（消除部分依赖）。
3NF：满足 2NF，且每个非主属性都不传递依赖于候选码。等价说法：对每个非平凡函数依赖 X → A，
或者 X 是超码，或者 A 是主属性。

## 3. BCNF 的定义
BCNF：对每个非平凡函数依赖 X → Y，X 都必须是超码。
与 3NF 的唯一区别：3NF 允许"决定因素不是超码，但被决定属性是主属性"的情况，
BCNF 不允许任何例外。

## 4. 经典例子
关系模式 学生选课(学生, 课程, 教师)，业务规则：每位教师只教一门课，每个学生每门课只选一位教师。
函数依赖： (学生, 课程) → 教师；教师 → 课程。
候选码是 (学生, 课程)。教师 → 课程 中决定因素"教师"不是超码，但"课程"是主属性，
所以该模式满足 3NF 但不满足 BCNF。把它分解为 授课(教师, 课程) 与 选课(学生, 教师) 后满足 BCNF，
但分解不再保持函数依赖 (学生, 课程) → 教师，这就是 3NF 与 BCNF 的权衡：
BCNF 能消除更多冗余，但可能丢失依赖保持性。

## 5. 规范化与反规范化
规范化减少冗余与更新异常，但会增加连接操作。实际系统常在统计报表、热点查询上做反规范化，
用可控冗余换取读性能，同时通过事务与约束保证一致性。
""",
    },
    {
        "course": "DB201", "owner": "t_zhang", "title": "实验指导：索引设计与查询优化",
        "visibility": "public", "filename": "lab_index_guide.md",
        "text": """# 实验指导：索引设计与查询优化

## 一、实验目的
理解 B+ 树索引的结构，掌握为查询设计索引的方法，能通过 EXPLAIN 判断索引是否生效。

## 二、索引基础
InnoDB 使用 B+ 树组织索引，聚簇索引的叶子节点存放整行数据，二级索引的叶子节点存放主键值，
因此通过二级索引查询非索引列时需要回表。
联合索引遵循最左前缀原则：索引 (a, b, c) 可以支撑 a、a+b、a+b+c 的等值查询与范围查询，
但无法支撑单独 b 或 c 的查询。

## 三、设计原则
1. 为高频 WHERE、JOIN、ORDER BY 涉及的列建索引；
2. 区分度高的列优先，例如学号、课程号，而不是性别这类低区分度列；
3. 联合索引把等值条件放前面，范围条件放后面；
4. 避免在索引列上使用函数或隐式类型转换，否则索引失效；
5. 索引不是越多越好，每个索引都会增加写入成本与存储开销。

## 四、事务与一致性
选课这类业务包含"校验容量、写选课记录、更新已选人数"多个步骤，必须放在同一事务里，
并对课程行加行锁（SELECT ... FOR UPDATE），否则并发选课可能把人数改成超过容量。
""",
    },
    {
        "course": "OS202", "owner": "t_li", "title": "第3讲 进程调度算法",
        "visibility": "public", "filename": "os_lecture03_sched.md",
        "text": """# 第3讲 进程调度算法

先来先服务 FCFS：实现简单，但对短作业不利，平均等待时间可能很长。
短作业优先 SJF：平均等待时间最短，但需要预知运行时间，且可能造成长作业饥饿。
时间片轮转 RR：按时间片轮流执行，响应时间好，时间片过大退化为 FCFS，过小则上下文切换开销增大。
多级反馈队列：兼顾响应与吞吐，新进程进入高优先级队列，用完时间片则降级。
优先级调度：可分为抢占式与非抢占式，需要解决低优先级进程饥饿问题，常用老化技术。
""",
    },
    {
        "course": "DB201", "owner": "s_zhangtf", "title": "我的范式复习笔记",
        "visibility": "private", "filename": "my_normalization_note.md",
        "text": """# 我的范式复习笔记

判断一个关系模式属于第几范式，我按这个顺序检查：
第一步看是否有复合属性或非原子值，有就不满足 1NF。
第二步求候选码，检查非主属性是否部分依赖候选码，部分依赖就停在 1NF。
第三步检查非主属性是否传递依赖候选码，有传递依赖就是 2NF。
第四步检查每个函数依赖的决定因素是否都是超码，是则达到 BCNF，否则只是 3NF。

老师课上举的"学生选课(学生, 课程, 教师)"例子，教师 → 课程 让模式停在 3NF，
分解成授课和选课两张表后才是 BCNF，但依赖 (学生,课程) → 教师 丢了，
所以考试里问"是否保持函数依赖"要答不保持。

我容易搞混的点：主属性是指包含在任一候选码中的属性，不是主码里的属性。
""",
    },
    {
        "course": "DB201", "owner": "s_linxy", "title": "林小雨的数据库复习笔记",
        "visibility": "private", "filename": "lin_normalization_note.md",
        "text": """# 林小雨的数据库复习笔记

这份笔记是私人资料，只有我自己能看到，用来验证权限隔离是否生效。
内容包括我对 BCNF 的理解：BCNF 要求所有非平凡函数依赖的决定因素都是超码。
""",
    },
]


def reset_all():
    conn = db.get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SET FOREIGN_KEY_CHECKS=0")
            for table in ("qa_logs", "chunks", "materials", "enrollments", "courses", "users"):
                cur.execute(f"TRUNCATE TABLE {table}")
            cur.execute("SET FOREIGN_KEY_CHECKS=1")
        conn.commit()
    finally:
        conn.close()

    try:
        client_col = rag.get_collection()
        client_col.delete(where={"course_id": {"$gte": 0}})
    except Exception as exc:
        print(f"[warn] 清空向量库时出现问题（可忽略）：{exc}")


def ensure_user(cur, username, real_name, role, student_no=None, email=None, password="123456"):
    cur.execute("SELECT id FROM users WHERE username=%s", (username,))
    row = cur.fetchone()
    if row:
        return row["id"]
    cur.execute(
        """INSERT INTO users (username, password_hash, role, real_name, student_no, email)
           VALUES (%s,%s,%s,%s,%s,%s)""",
        (username, generate_password_hash(password), role, real_name, student_no, email),
    )
    return cur.lastrowid


def ingest_material(course_id, owner_id, item):
    text = item["text"]
    pieces = rag.split_chunks(text)

    folder = os.path.join(Config.UPLOAD_DIR, str(course_id))
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, item["filename"])
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)

    with db.transaction() as cur:
        cur.execute(
            """INSERT INTO materials (course_id, owner_id, title, filename, stored_path,
                                      file_type, size_bytes, visibility, index_status, chunk_count)
               VALUES (%s,%s,%s,%s,%s,'.md',%s,%s,'pending',%s)""",
            (course_id, owner_id, item["title"], item["filename"], path,
             os.path.getsize(path), item["visibility"], len(pieces)),
        )
        material_id = cur.lastrowid
        cur.executemany(
            "INSERT INTO chunks (material_id, chunk_index, content, char_len) VALUES (%s,%s,%s,%s)",
            [(material_id, i, p, len(p)) for i, p in enumerate(pieces)],
        )
        cur.execute("SELECT id, chunk_index, content FROM chunks WHERE material_id=%s ORDER BY chunk_index",
                    (material_id,))
        rows = cur.fetchall()

    rag.index_chunks([
        {
            "chunk_id": r["id"], "material_id": material_id, "course_id": course_id,
            "owner_id": owner_id, "visibility": item["visibility"],
            "chunk_index": r["chunk_index"], "content": r["content"],
        }
        for r in rows
    ])

    with db.transaction() as cur:
        cur.execute("UPDATE materials SET index_status='ready' WHERE id=%s", (material_id,))
    return material_id, len(pieces)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="清空后重建")
    args = parser.parse_args()

    print("[1/5] 建表 ...")
    db.init_schema()

    if args.reset:
        print("[1.5] 清空旧数据 ...")
        reset_all()

    with db.query() as cur:
        cur.execute("SELECT COUNT(*) AS n FROM users")
        if cur.fetchone()["n"] > 0 and not args.reset:
            print("已有数据，跳过（如需重建请加 --reset）。")
            return

    print("[2/5] 创建教师与学生账号 ...")
    teacher_ids, student_ids = {}, {}
    with db.transaction() as cur:
        for username, real_name, email in TEACHER:
            teacher_ids[username] = ensure_user(cur, username, real_name, "teacher", email=email)
        for username, real_name, student_no in STUDENTS:
            student_ids[username] = ensure_user(cur, username, real_name, "student", student_no=student_no)

    print("[3/5] 创建课程 ...")
    course_ids = {}
    with db.transaction() as cur:
        for code, name, teacher, term, capacity, desc in COURSES:
            cur.execute("SELECT id FROM courses WHERE course_code=%s", (code,))
            row = cur.fetchone()
            if row:
                course_ids[code] = row["id"]
                continue
            cur.execute(
                """INSERT INTO courses (course_code, name, teacher_id, term, capacity, enrolled_count, description)
                   VALUES (%s,%s,%s,%s,%s,0,%s)""",
                (code, name, teacher_ids[teacher], term, capacity, desc),
            )
            course_ids[code] = cur.lastrowid

    print("[4/5] 建立选课关系 ...")
    with db.transaction() as cur:
        for student, codes in ENROLL:
            for code in codes:
                cur.execute(
                    "SELECT id FROM enrollments WHERE course_id=%s AND student_id=%s",
                    (course_ids[code], student_ids[student]),
                )
                if cur.fetchone():
                    continue
                cur.execute(
                    "INSERT INTO enrollments (course_id, student_id, status) VALUES (%s,%s,'active')",
                    (course_ids[code], student_ids[student]),
                )
        cur.execute(
            """UPDATE courses c SET enrolled_count=
                   (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id AND e.status='active')"""
        )

    print("[5/5] 上传示例资料并建立向量索引（首次会加载 BGE 模型，稍等）...")
    for item in MATERIALS:
        course_id = course_ids[item["course"]]
        owner_key = item["owner"]
        owner_id = teacher_ids.get(owner_key) or student_ids.get(owner_key)
        with db.query() as cur:
            cur.execute("SELECT id FROM materials WHERE title=%s AND course_id=%s", (item["title"], course_id))
            if cur.fetchone():
                print(f"  - 跳过已存在：{item['title']}")
                continue
        mid, n = ingest_material(course_id, owner_id, item)
        print(f"  - {item['title']}：{n} 个片段，向量已写入（material_id={mid}）")

    print("\n完成。测试账号（密码统一 123456）：")
    print("  教师：t_zhang 张启明 / t_li 李文博")
    print("  学生：s_zhangtf 张添富 / s_yuzy 于振尧 / s_yuanbw 苑博为 / s_linxy 林小雨")


if __name__ == "__main__":
    sys.exit(main())
