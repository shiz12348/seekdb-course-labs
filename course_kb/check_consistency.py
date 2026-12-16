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
    vector_metas = {}
    offset = 0
    while True:
        batch = col.get(limit=LIMIT, offset=offset, include=["metadatas"])
        ids = batch.get("ids", [])
        if not ids:
            break
        metas = batch.get("metadatas") or [None] * len(ids)
        for vid, meta in zip(ids, metas):
            found.add(str(vid))
            vector_metas[str(vid)] = meta or {}
        offset += LIMIT
        if offset > vector_total + LIMIT:
            break

    missing = chunk_ids - found
    orphans = found - chunk_ids
    if missing:
        problems.append(f"[向量] 有 {len(missing)} 个分块没有向量（示例 chunk_id={sorted(missing)[:5]}）")
    if orphans:
        problems.append(f"[向量] 有 {len(orphans)} 条孤儿向量（示例 id={sorted(orphans)[:5]}），应清理")

    # 4) 向量 metadata 的权限字段与业务库是否一致（改可见性/改归属后是否同步）
    with db.query() as cur:
        cur.execute(
            """SELECT ch.id AS chunk_id, m.course_id, m.owner_id, m.visibility
               FROM chunks ch JOIN materials m ON m.id = ch.material_id"""
        )
        biz_rows = cur.fetchall()
    meta_mismatch = 0
    for r in biz_rows:
        meta = vector_metas.get(str(r["chunk_id"]))
        if not meta:
            continue
        bad = []
        if meta.get("course_id") != r["course_id"]:
            bad.append("course_id")
        if meta.get("owner_id") != r["owner_id"]:
            bad.append("owner_id")
        if str(meta.get("visibility")) != str(r["visibility"]):
            bad.append("visibility")
        if bad:
            meta_mismatch += 1
            if meta_mismatch <= 5:
                problems.append(
                    f"[元数据] chunk_id={r['chunk_id']} 的向量 metadata 与业务库不一致：{','.join(bad)}"
                )
    if meta_mismatch > 5:
        problems.append(f"[元数据] 共 {meta_mismatch} 条向量 metadata 与业务库不一致，可对相关资料重建索引")

    print("=" * 62)
    print(f"业务库：资料 {len(materials)} 份，分块 {len(chunk_ids)} 条")
    print(f"向量库：{vector_total} 条向量，元数据权限校验 {len(biz_rows) - meta_mismatch}/{len(biz_rows)} 条一致")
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
