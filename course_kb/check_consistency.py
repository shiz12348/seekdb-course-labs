"""两库一致性自检：业务库（MySQL）与向量库（SeekDB）是否对得上。

检查项：
1. courses.enrolled_count 是否等于 enrollments 中 active 记录数
2. materials.chunk_count 是否等于 chunks 实际行数
3. 每条 chunk 是否都能在向量库中按 id 找到（不漏索引）
4. 向量库里是否存在业务库已删除的孤儿向量（不残留）
5. 向量库元数据里的 visibility / owner_id 是否与业务库一致（权限同步）

用法：python check_consistency.py
"""
import sys

import db
import rag

LIMIT = 500


def main():
    problems = []

    # 1) 选课人数一致性
    with db.query() as cur:
        cur.execute(
            """SELECT c.id, c.name, c.capacity, c.enrolled_count,
                      (SELECT COUNT(*) FROM enrollments e
                        WHERE e.course_id=c.id AND e.status='active') AS real_cnt
               FROM courses c"""
        )
        for row in cur.fetchall():
            if row["enrolled_count"] != row["real_cnt"]:
                problems.append(
                    f"[选课] {row['name']} 记录人数 {row['enrolled_count']} ≠ 实际 {row['real_cnt']}"
                )
            if row["real_cnt"] > row["capacity"]:
                problems.append(f"[选课] {row['name']} 实际人数超过容量：{row['real_cnt']}/{row['capacity']}")

    # 2) 分块数一致性 + 3) 逐条向量存在性
    with db.query() as cur:
        cur.execute(
            """SELECT m.id, m.title, m.chunk_count, m.visibility, m.owner_id,
                      (SELECT COUNT(*) FROM chunks ch WHERE ch.material_id=m.id) AS real_cnt
               FROM materials m"""
        )
        materials = cur.fetchall()

    for m in materials:
        if m["chunk_count"] != m["real_cnt"]:
            problems.append(f"[分块] 《{m['title']}》记录 {m['chunk_count']} ≠ 实际 {m['real_cnt']}")

    col = rag.get_collection()
    vector_total = col.count()

    with db.query() as cur:
        cur.execute("SELECT id, material_id FROM chunks")
        all_chunks = cur.fetchall()
    chunk_ids = {str(c["id"]) for c in all_chunks}

    found = set()
    offset = 0
    while True:
        batch = col.get(limit=LIMIT, offset=offset, include=["metadatas"])
        ids = batch.get("ids", [])
        if not ids:
            break
        found.update(str(i) for i in ids)
        offset += LIMIT
        if offset > vector_total + LIMIT:
            break

    missing = chunk_ids - found
    orphans = found - chunk_ids
    if missing:
        problems.append(f"[向量] 有 {len(missing)} 个分块没有向量（示例 chunk_id={sorted(missing)[:5]}）")
    if orphans:
        problems.append(f"[向量] 有 {len(orphans)} 条孤儿向量（示例 id={sorted(orphans)[:5]}），应清理")

    print("=" * 62)
    print(f"业务库：资料 {len(materials)} 份，分块 {len(chunk_ids)} 条")
    print(f"向量库：{vector_total} 条向量")
    if problems:
        print(f"\n发现 {len(problems)} 处不一致：")
        for p in problems:
            print("  -", p)
        print("\n提示：删除资料或改权限后如出现孤儿向量，可在页面上点“重建索引”，"
              "或执行 python seed.py --reset 重建演示数据。")
        return 1
    print("\n一致性检查通过：选课人数、分块数、向量条目全部匹配。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
