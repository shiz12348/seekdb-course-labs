"""基于 SeekDB 的智能课程管理与学习知识库系统 —— Flask 主程序。

业务数据（用户/课程/选课/资料/分块/问答）存 MySQL，语义检索存 SeekDB。
两库通过 chunks.id 关联：MySQL 里的一行分块 == 向量库里的一条向量。
"""
import os
import shutil
import time
import uuid
from datetime import datetime

import pymysql
from flask import (
    Flask, abort, flash, g, jsonify, redirect, render_template, request,
    session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

import db
import rag
from config import Config

app = Flask(__name__)
app.config.from_object(Config)
app.config["MAX_CONTENT_LENGTH"] = Config.MAX_UPLOAD_MB * 1024 * 1024
app.config["JSON_AS_ASCII"] = False


class BusinessError(Exception):
    """可预期的业务异常（容量不足、重复选课、无权限等），直接提示给用户。"""


# ---------------------------------------------------------------------------
# 登录态与权限
# ---------------------------------------------------------------------------
def current_user():
    if "user" not in g:
        uid = session.get("uid")
        if not uid:
            g.user = None
        else:
            with db.query() as cur:
                cur.execute(
                    "SELECT id, username, role, real_name, student_no, email FROM users WHERE id=%s",
                    (uid,),
                )
                g.user = cur.fetchone()
    return g.user


def login_required(view):
    from functools import wraps

    @wraps(view)
    def wrapper(*args, **kwargs):
        if not current_user():
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapper


def role_required(role):
    from functools import wraps

    def deco(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login"))
            if user["role"] != role:
                abort(403, description=f"该操作仅限{('教师' if role == 'teacher' else '学生')}使用。")
            return view(*args, **kwargs)

        return wrapper

    return deco


@app.before_request
def load_user():
    current_user()


@app.context_processor
def inject_user():
    return {"user": current_user(), "now": datetime.now()}


# ---------------------------------------------------------------------------
# 课程访问控制
# ---------------------------------------------------------------------------
def get_course(course_id):
    with db.query() as cur:
        cur.execute(
            """SELECT c.*, u.real_name AS teacher_name
               FROM courses c JOIN users u ON u.id = c.teacher_id
               WHERE c.id = %s""",
            (course_id,),
        )
        course = cur.fetchone()
    if not course:
        abort(404, description="课程不存在。")
    return course


def enrollment_of(course_id, student_id):
    with db.query() as cur:
        cur.execute(
            "SELECT * FROM enrollments WHERE course_id=%s AND student_id=%s",
            (course_id, student_id),
        )
        return cur.fetchone()


def course_access(course_id):
    """返回 (course, is_teacher_owner, is_enrolled)。无权访问时抛 403。"""
    user = current_user()
    course = get_course(course_id)
    is_owner = user["role"] == "teacher" and course["teacher_id"] == user["id"]
    enroll = None
    if user["role"] == "student":
        enroll = enrollment_of(course_id, user["id"])
    if not is_owner and not (enroll and enroll["status"] == "active"):
        if user["role"] == "teacher":
            abort(403, description="只有该课程的授课教师才能管理本课程的资料。")
        abort(403, description="你不在该课程中：请先选课，或联系授课教师。")
    return course, is_owner, bool(enroll and enroll["status"] == "active")


# ---------------------------------------------------------------------------
# 认证
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return redirect(url_for("courses") if current_user() else url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        with db.query() as cur:
            cur.execute("SELECT * FROM users WHERE username=%s", (username,))
            row = cur.fetchone()
        if not row or not check_password_hash(row["password_hash"], password):
            flash("用户名或密码不正确。", "error")
            return render_template("login.html", username=username), 401
        session.clear()
        session["uid"] = row["id"]
        session["role"] = row["role"]
        return redirect(request.args.get("next") or url_for("courses"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        real_name = request.form.get("real_name", "").strip()
        student_no = request.form.get("student_no", "").strip()
        email = request.form.get("email", "").strip()

        if len(username) < 3 or len(password) < 6 or not real_name:
            flash("用户名至少 3 位、密码至少 6 位，姓名不能为空。", "error")
            return render_template("register.html"), 400
        try:
            with db.transaction() as cur:
                cur.execute("SELECT id FROM users WHERE username=%s", (username,))
                if cur.fetchone():
                    raise BusinessError("该用户名已被占用。")
                cur.execute(
                    """INSERT INTO users (username, password_hash, role, real_name, student_no, email)
                       VALUES (%s, %s, 'student', %s, %s, %s)""",
                    (username, generate_password_hash(password), real_name, student_no or None, email or None),
                )
        except BusinessError as exc:
            flash(str(exc), "error")
            return render_template("register.html"), 400
        flash("注册成功，请登录。", "ok")
        return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = current_user()
    if request.method == "POST":
        real_name = request.form.get("real_name", "").strip()
        email = request.form.get("email", "").strip()
        new_pwd = request.form.get("new_password", "").strip()
        if not real_name:
            flash("姓名不能为空。", "error")
            return render_template("profile.html"), 400
        with db.transaction() as cur:
            cur.execute("UPDATE users SET real_name=%s, email=%s WHERE id=%s", (real_name, email or None, user["id"]))
            if new_pwd:
                if len(new_pwd) < 6:
                    raise BusinessError("新密码至少 6 位。")
                cur.execute("UPDATE users SET password_hash=%s WHERE id=%s",
                            (generate_password_hash(new_pwd), user["id"]))
        flash("个人信息已更新。", "ok")
        return redirect(url_for("profile"))
    return render_template("profile.html")


# ---------------------------------------------------------------------------
# 课程列表 / 选课 / 退课
# ---------------------------------------------------------------------------
@app.route("/courses")
@login_required
def courses():
    user = current_user()
    q = request.args.get("q", "").strip()
    status_filter = request.args.get("status", "") if user["role"] == "student" else ""
    like = f"%{q}%" if q else None

    with db.query() as cur:
        if user["role"] == "student":
            sql = """SELECT c.*, u.real_name AS teacher_name,
                            (SELECT e.status FROM enrollments e
                              WHERE e.course_id=c.id AND e.student_id=%s) AS my_status
                     FROM courses c JOIN users u ON u.id=c.teacher_id
                     WHERE 1=1"""
            params = [user["id"]]
            if like:
                sql += """ AND (c.course_code LIKE %s OR c.name LIKE %s
                              OR c.term LIKE %s OR u.real_name LIKE %s)"""
                params += [like, like, like, like]
            if status_filter == "selected":
                sql += """ AND EXISTS (SELECT 1 FROM enrollments e
                              WHERE e.course_id=c.id AND e.student_id=%s
                                AND e.status='active')"""
                params.append(user["id"])
            elif status_filter == "unselected":
                sql += """ AND NOT EXISTS (SELECT 1 FROM enrollments e
                                      WHERE e.course_id=c.id AND e.student_id=%s
                                        AND e.status='active')"""
                params.append(user["id"])
            else:
                status_filter = ""
            sql += " ORDER BY c.id"
            cur.execute(sql, params)
        else:
            sql = """SELECT c.*, u.real_name AS teacher_name,
                            (SELECT COUNT(*) FROM enrollments e
                              WHERE e.course_id=c.id AND e.status='active') AS active_count
                     FROM courses c JOIN users u ON u.id=c.teacher_id
                     WHERE c.teacher_id=%s"""
            params = [user["id"]]
            if like:
                sql += """ AND (c.course_code LIKE %s OR c.name LIKE %s
                              OR c.term LIKE %s OR u.real_name LIKE %s)"""
                params += [like, like, like, like]
            sql += " ORDER BY c.id"
            cur.execute(sql, params)
        rows = cur.fetchall()

    for c in rows:
        c["is_mine"] = (user["role"] == "teacher" and c["teacher_id"] == user["id"])
    return render_template("courses.html", courses=rows, q=q, status=status_filter)


def _parse_course_form():
    """解析并校验课程表单，返回可写入 courses 表的数据。"""
    data = {
        "course_code": request.form.get("course_code", "").strip(),
        "name": request.form.get("name", "").strip(),
        "term": request.form.get("term", "").strip(),
        "capacity_raw": request.form.get("capacity", "").strip(),
        "description": request.form.get("description", "").strip(),
    }
    errors = []
    if not data["course_code"]:
        errors.append("课程号不能为空")
    elif len(data["course_code"]) > 30:
        errors.append("课程号不能超过 30 个字符")
    if not data["name"]:
        errors.append("课程名称不能为空")
    elif len(data["name"]) > 100:
        errors.append("课程名称不能超过 100 个字符")
    if not data["term"]:
        errors.append("学期不能为空")
    elif len(data["term"]) > 30:
        errors.append("学期不能超过 30 个字符")
    capacity = None
    try:
        capacity = int(data["capacity_raw"])
    except (TypeError, ValueError):
        errors.append("课程容量必须是正整数")
    else:
        if capacity <= 0:
            errors.append("课程容量必须大于 0")
    if errors:
        raise BusinessError("；".join(errors) + "。")
    return {
        "course_code": data["course_code"],
        "name": data["name"],
        "term": data["term"],
        "capacity": capacity,
        "description": data["description"] or None,
    }


def _owned_course_or_abort(course_id):
    """取课程并确认当前教师是课程负责人，否则返回 403/404。"""
    user = current_user()
    course = get_course(course_id)
    if course["teacher_id"] != user["id"]:
        abort(403, description="只能管理自己负责的课程。")
    return course


@app.route("/courses/new", methods=["GET", "POST"])
@role_required("teacher")
def new_course():
    if request.method == "POST":
        try:
            data = _parse_course_form()
            with db.transaction() as cur:
                cur.execute("SELECT id FROM courses WHERE course_code=%s",
                            (data["course_code"],))
                if cur.fetchone():
                    raise BusinessError(f"课程号 {data['course_code']} 已存在。")
                cur.execute(
                    """INSERT INTO courses
                       (course_code, name, teacher_id, term, capacity, enrolled_count, description)
                       VALUES (%s,%s,%s,%s,%s,0,%s)""",
                    (data["course_code"], data["name"], current_user()["id"],
                     data["term"], data["capacity"], data["description"]),
                )
                new_id = cur.lastrowid
            flash("课程创建成功。", "ok")
            return redirect(url_for("course_detail", course_id=new_id))
        except BusinessError as exc:
            flash(str(exc), "error")
            return render_template("course_form.html", course=None,
                                   form=request.form), 400
        except pymysql.err.IntegrityError:
            flash("课程号已存在或数据不符合约束，请检查后重试。", "error")
            return render_template("course_form.html", course=None,
                                   form=request.form), 400
    return render_template("course_form.html", course=None, form={})


@app.route("/courses/<int:course_id>/edit", methods=["GET", "POST"])
@role_required("teacher")
def edit_course(course_id):
    course = _owned_course_or_abort(course_id)
    if request.method == "POST":
        try:
            data = _parse_course_form()
            with db.transaction() as cur:
                cur.execute("SELECT teacher_id FROM courses WHERE id=%s FOR UPDATE",
                            (course_id,))
                current = cur.fetchone()
                if not current:
                    raise BusinessError("课程不存在。")
                if current["teacher_id"] != current_user()["id"]:
                    abort(403, description="只能管理自己负责的课程。")
                cur.execute(
                    "SELECT id FROM courses WHERE course_code=%s AND id<>%s",
                    (data["course_code"], course_id),
                )
                if cur.fetchone():
                    raise BusinessError(f"课程号 {data['course_code']} 已存在。")
                cur.execute(
                    "SELECT COUNT(*) AS n FROM enrollments WHERE course_id=%s AND status='active'",
                    (course_id,),
                )
                active = cur.fetchone()["n"]
                if data["capacity"] < active:
                    raise BusinessError(f"课程容量不能小于当前在修人数（{active}）。")
                cur.execute(
                    """UPDATE courses
                       SET course_code=%s, name=%s, term=%s, capacity=%s, description=%s
                       WHERE id=%s""",
                    (data["course_code"], data["name"], data["term"],
                     data["capacity"], data["description"], course_id),
                )
            flash("课程信息已更新。", "ok")
            return redirect(url_for("course_detail", course_id=course_id))
        except BusinessError as exc:
            flash(str(exc), "error")
            return render_template("course_form.html", course=course,
                                   form=request.form), 400
        except pymysql.err.IntegrityError:
            flash("保存失败：课程号已存在或数据不符合约束。", "error")
            return render_template("course_form.html", course=course,
                                   form=request.form), 400
    form = {k: course[k] for k in ("course_code", "name", "term", "capacity", "description")}
    return render_template("course_form.html", course=course, form=form)


@app.route("/courses/<int:course_id>/delete", methods=["POST"])
@role_required("teacher")
def delete_course(course_id):
    _owned_course_or_abort(course_id)
    stored_paths = []
    try:
        with db.transaction() as cur:
            cur.execute("SELECT id FROM courses WHERE id=%s FOR UPDATE", (course_id,))
            if not cur.fetchone():
                raise BusinessError("课程不存在。")
            cur.execute(
                "SELECT COUNT(*) AS n FROM enrollments WHERE course_id=%s AND status='active'",
                (course_id,),
            )
            active = cur.fetchone()["n"]
            if active:
                raise BusinessError(
                    f"课程还有 {active} 名在修学生，请先让学生退课后再删除。"
                )
            cur.execute("SELECT stored_path FROM materials WHERE course_id=%s", (course_id,))
            stored_paths = [row["stored_path"] for row in cur.fetchall()]
            cur.execute("DELETE FROM courses WHERE id=%s", (course_id,))

        vector_error = None
        try:
            rag.delete_course_vectors(course_id)
        except Exception as exc:
            vector_error = exc
        for path in stored_paths:
            try:
                if path and os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
        shutil.rmtree(os.path.join(Config.UPLOAD_DIR, str(course_id)), ignore_errors=True)
        if vector_error:
            flash(f"课程已删除，但向量清理失败：{vector_error}。请运行 check_consistency.py 检查。",
                  "error")
        else:
            flash("课程已删除，资料、分块与向量已同步清理。", "ok")
    except BusinessError as exc:
        flash(str(exc), "error")
    return redirect(url_for("courses"))


@app.route("/courses/<int:course_id>/enroll", methods=["POST"])
@role_required("student")
def enroll(course_id):
    user = current_user()
    try:
        # 多步骤业务放进一个事务：锁定课程行 → 校验容量与重复选课 → 写选课记录 → 更新已选人数
        with db.transaction() as cur:
            cur.execute("SELECT capacity, enrolled_count FROM courses WHERE id=%s FOR UPDATE", (course_id,))
            course = cur.fetchone()
            if not course:
                raise BusinessError("课程不存在。")

            cur.execute(
                "SELECT status FROM enrollments WHERE course_id=%s AND student_id=%s",
                (course_id, user["id"]),
            )
            exist = cur.fetchone()
            if exist and exist["status"] == "active":
                raise BusinessError("你已经选过这门课了，不能重复选课。")

            cur.execute(
                "SELECT COUNT(*) AS n FROM enrollments WHERE course_id=%s AND status='active'",
                (course_id,),
            )
            active = cur.fetchone()["n"]
            if active >= course["capacity"]:
                raise BusinessError(f"课程容量不足（{active}/{course['capacity']}），选课失败。")

            if exist:
                cur.execute(
                    "UPDATE enrollments SET status='active' WHERE course_id=%s AND student_id=%s",
                    (course_id, user["id"]),
                )
            else:
                cur.execute(
                    "INSERT INTO enrollments (course_id, student_id, status) VALUES (%s,%s,'active')",
                    (course_id, user["id"]),
                )
            cur.execute(
                "UPDATE courses SET enrolled_count=%s WHERE id=%s", (active + 1, course_id)
            )
        flash("选课成功。", "ok")
    except BusinessError as exc:
        flash(str(exc), "error")
    return redirect(request.referrer or url_for("courses"))


@app.route("/courses/<int:course_id>/dropout", methods=["POST"])
@role_required("student")
def dropout(course_id):
    user = current_user()
    try:
        with db.transaction() as cur:
            cur.execute("SELECT capacity FROM courses WHERE id=%s FOR UPDATE", (course_id,))
            if not cur.fetchone():
                raise BusinessError("课程不存在。")
            cur.execute(
                "SELECT id FROM enrollments WHERE course_id=%s AND student_id=%s AND status='active'",
                (course_id, user["id"]),
            )
            if not cur.fetchone():
                raise BusinessError("你尚未选修该课程。")
            cur.execute(
                "UPDATE enrollments SET status='dropped' WHERE course_id=%s AND student_id=%s",
                (course_id, user["id"]),
            )
            cur.execute(
                """UPDATE courses SET enrolled_count=
                       (SELECT COUNT(*) FROM enrollments WHERE course_id=%s AND status='active')
                   WHERE id=%s""",
                (course_id, course_id),
            )
        flash("退课成功。", "ok")
    except BusinessError as exc:
        flash(str(exc), "error")
    return redirect(request.referrer or url_for("courses"))


# ---------------------------------------------------------------------------
# 课程详情（资料列表）
# ---------------------------------------------------------------------------
@app.route("/courses/<int:course_id>")
@login_required
def course_detail(course_id):
    user = current_user()
    try:
        course, is_owner, is_enrolled = course_access(course_id)
    except BusinessError as exc:
        abort(403, description=str(exc))

    q = request.args.get("q", "").strip()
    file_type = request.args.get("file_type", "").strip()
    if file_type not in Config.ALLOWED_EXT:
        file_type = ""
    visibility_filter = request.args.get("visibility", "").strip()
    if visibility_filter not in ("public", "private"):
        visibility_filter = ""
    like = f"%{q}%" if q else None

    with db.query() as cur:
        # 教师与学生使用同一资料可见范围：本课程公开资料 + 本人上传的资料。
        # 教师不会看到（也无法检索到）学生上传的私有笔记。
        conditions = "m.course_id=%s AND (m.visibility='public' OR m.owner_id=%s)"
        params = [course_id, user["id"]]
        if like:
            conditions += " AND (m.title LIKE %s OR m.filename LIKE %s)"
            params += [like, like]
        if file_type:
            conditions += " AND m.file_type=%s"
            params.append(file_type)
        if visibility_filter:
            conditions += " AND m.visibility=%s"
            params.append(visibility_filter)
        cur.execute(
            f"""SELECT m.*, u.real_name AS owner_name, u.role AS owner_role
                FROM materials m JOIN users u ON u.id=m.owner_id
                WHERE {conditions}
                ORDER BY m.uploaded_at DESC""",
            params,
        )
        materials = cur.fetchall()

        cur.execute(
            """SELECT COUNT(*) AS total,
                      SUM(m.visibility='public') AS public_cnt,
                      SUM(m.visibility='private') AS private_cnt,
                      SUM(m.index_status='ready') AS ready_cnt
               FROM materials m
               WHERE m.course_id=%s AND (m.visibility='public' OR m.owner_id=%s)""",
            (course_id, user["id"]),
        )
        mstat = cur.fetchone()

        if is_owner:
            cur.execute(
                """SELECT u.real_name, u.student_no, e.status, e.created_at
                   FROM enrollments e JOIN users u ON u.id=e.student_id
                   WHERE e.course_id=%s ORDER BY e.created_at""",
                (course_id,),
            )
            students = cur.fetchall()
        else:
            students = []

    return render_template(
        "course_detail.html", course=course, materials=materials, mstat=mstat,
        is_owner=is_owner, is_enrolled=is_enrolled, students=students,
        max_mb=Config.MAX_UPLOAD_MB, allowed=", ".join(sorted(Config.ALLOWED_EXT)),
        file_types=sorted(Config.ALLOWED_EXT), q=q, file_type=file_type,
        visibility_filter=visibility_filter,
    )


# ---------------------------------------------------------------------------
# 资料上传 / 删除 / 可见性
# ---------------------------------------------------------------------------
def _save_upload(course_id):
    file = request.files.get("file")
    if not file or not file.filename:
        raise BusinessError("请选择要上传的文件。")

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in Config.ALLOWED_EXT:
        raise BusinessError(f"文件类型不合法：只允许 {'/'.join(sorted(Config.ALLOWED_EXT))}。")

    if request.content_length and request.content_length > Config.MAX_UPLOAD_MB * 1024 * 1024:
        raise BusinessError(f"文件超过大小限制（{Config.MAX_UPLOAD_MB} MB）。")

    folder = os.path.join(Config.UPLOAD_DIR, str(course_id))
    os.makedirs(folder, exist_ok=True)
    stored_name = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(folder, stored_name)
    file.save(path)

    size = os.path.getsize(path)
    if size == 0:
        os.remove(path)
        raise BusinessError("上传的文件是空的。")
    if size > Config.MAX_UPLOAD_MB * 1024 * 1024:
        os.remove(path)
        raise BusinessError(f"文件超过大小限制（{Config.MAX_UPLOAD_MB} MB）。")

    return file.filename, path, ext, size


@app.route("/courses/<int:course_id>/materials", methods=["POST"])
@login_required
def upload_material(course_id):
    user = current_user()
    try:
        course, is_owner, is_enrolled = course_access(course_id)
    except BusinessError as exc:
        abort(403, description=str(exc))

    title = request.form.get("title", "").strip()
    path = None
    try:
        filename, path, ext, size = _save_upload(course_id)
        title = title or os.path.splitext(filename)[0]

        # 教师资料默认公开（学生可见），学生资料强制私有（只有自己可见）
        if is_owner:
            visibility = request.form.get("visibility", "public")
            if visibility not in ("public", "private"):
                visibility = "public"
        else:
            visibility = "private"

        text = rag.extract_text(path, ext)
        pieces = rag.split_chunks(text)
        if not pieces:
            raise BusinessError("文件里没有可提取的文字（可能是扫描版 PDF），无法建立检索索引。")

        material_id = None
        with db.transaction() as cur:
            cur.execute(
                """INSERT INTO materials (course_id, owner_id, title, filename, stored_path,
                                          file_type, size_bytes, visibility, index_status, chunk_count)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'pending',%s)""",
                (course_id, user["id"], title[:200], filename[:255], path, ext, size,
                 visibility, len(pieces)),
            )
            material_id = cur.lastrowid
            chunk_rows = [(material_id, i, p, len(p)) for i, p in enumerate(pieces)]
            cur.executemany(
                "INSERT INTO chunks (material_id, chunk_index, content, char_len) VALUES (%s,%s,%s,%s)",
                chunk_rows,
            )
            cur.execute("SELECT id, chunk_index, content FROM chunks WHERE material_id=%s ORDER BY chunk_index",
                        (material_id,))
            stored_chunks = cur.fetchall()

        # 业务库落库成功后再写向量库；向量化失败不影响已上传的文件，只标记索引失败
        try:
            rag.index_chunks([
                {
                    "chunk_id": c["id"], "material_id": material_id, "course_id": course_id,
                    "owner_id": user["id"], "visibility": visibility,
                    "chunk_index": c["chunk_index"], "content": c["content"],
                }
                for c in stored_chunks
            ])
            with db.transaction() as cur:
                cur.execute("UPDATE materials SET index_status='ready' WHERE id=%s", (material_id,))
            flash(f"上传成功，已切分为 {len(stored_chunks)} 个片段并写入向量库。", "ok")
        except Exception as exc:
            with db.transaction() as cur:
                cur.execute("UPDATE materials SET index_status='failed' WHERE id=%s", (material_id,))
            flash(f"文件已保存，但向量索引失败：{exc}。可稍后重新索引。", "error")

    except BusinessError as exc:
        if path and os.path.exists(path):
            os.remove(path)
        flash(str(exc), "error")
    except ValueError as exc:
        if path and os.path.exists(path):
            os.remove(path)
        flash(str(exc), "error")

    return redirect(url_for("course_detail", course_id=course_id))


@app.route("/materials/<int:material_id>/delete", methods=["POST"])
@login_required
def delete_material(material_id):
    user = current_user()
    with db.query() as cur:
        cur.execute(
            """SELECT m.*, c.teacher_id FROM materials m JOIN courses c ON c.id=m.course_id
               WHERE m.id=%s""",
            (material_id,),
        )
        m = cur.fetchone()
    if not m:
        abort(404, description="资料不存在。")

    # 权限：只有上传者本人可以删除；课程教师不能删除或修改学生的私有资料
    if user["id"] != m["owner_id"]:
        abort(403, description="你只能删除自己上传的资料。")

    try:
        # 先业务库（在同一事务里删分块与资料元数据），再删向量库，保证不会残留可检索的幽灵片段
        with db.transaction() as cur:
            cur.execute("DELETE FROM chunks WHERE material_id=%s", (material_id,))
            cur.execute("DELETE FROM materials WHERE id=%s", (material_id,))
        if os.path.exists(m["stored_path"]):
            os.remove(m["stored_path"])
        try:
            rag.delete_material_vectors(material_id)
        except Exception as exc:
            flash(f"资料已删除，但向量清理失败：{exc}。请执行重新索引修复。", "error")
            return redirect(url_for("course_detail", course_id=m["course_id"]))
        flash("资料已删除，对应检索数据已同步清理。", "ok")
    except Exception as exc:
        flash(f"删除失败：{exc}", "error")

    return redirect(url_for("course_detail", course_id=m["course_id"]))


@app.route("/materials/<int:material_id>/visibility", methods=["POST"])
@role_required("teacher")
def change_visibility(material_id):
    user = current_user()
    new_vis = request.form.get("visibility", "private")
    if new_vis not in ("public", "private"):
        abort(400, description="可见性参数不合法。")

    with db.query() as cur:
        cur.execute(
            """SELECT m.*, c.teacher_id FROM materials m JOIN courses c ON c.id=m.course_id
               WHERE m.id=%s""",
            (material_id,),
        )
        m = cur.fetchone()
    if not m:
        abort(404, description="资料不存在。")
    if m["teacher_id"] != user["id"] or m["owner_id"] != user["id"]:
        abort(403, description="只能调整自己负责课程中本人上传的教学资料的可见性。")

    with db.transaction() as cur:
        cur.execute("UPDATE materials SET visibility=%s WHERE id=%s", (new_vis, material_id))

    # 可见性变化后立即重建该资料的向量元数据，避免旧权限还能被检索到
    try:
        reindex_material(material_id)
        flash(f"可见性已改为 {'公开' if new_vis == 'public' else '私有'}，检索索引已同步。", "ok")
    except Exception as exc:
        flash(f"可见性已修改，但索引同步失败：{exc}", "error")
    return redirect(url_for("course_detail", course_id=m["course_id"]))


def reindex_material(material_id):
    """按当前业务库状态重建某份资料的向量（用于可见性变更、索引失败重试）。"""
    with db.query() as cur:
        cur.execute(
            """SELECT m.id, m.course_id, m.owner_id, m.visibility
               FROM materials m WHERE m.id=%s""",
            (material_id,),
        )
        m = cur.fetchone()
        if not m:
            return
        cur.execute("SELECT id, chunk_index, content FROM chunks WHERE material_id=%s ORDER BY chunk_index",
                    (material_id,))
        rows = cur.fetchall()

    rag.delete_material_vectors(material_id)
    if rows:
        rag.index_chunks([
            {
                "chunk_id": r["id"], "material_id": m["id"], "course_id": m["course_id"],
                "owner_id": m["owner_id"], "visibility": m["visibility"],
                "chunk_index": r["chunk_index"], "content": r["content"],
            }
            for r in rows
        ])
    with db.transaction() as cur:
        cur.execute("UPDATE materials SET index_status='ready' WHERE id=%s", (material_id,))


@app.route("/materials/<int:material_id>/reindex", methods=["POST"])
@login_required
def reindex(material_id):
    user = current_user()
    with db.query() as cur:
        cur.execute(
            """SELECT m.*, c.teacher_id FROM materials m JOIN courses c ON c.id=m.course_id
               WHERE m.id=%s""",
            (material_id,),
        )
        m = cur.fetchone()
    if not m:
        abort(404, description="资料不存在。")
    if user["id"] != m["owner_id"]:
        abort(403, description="只能重建自己上传资料的索引。")
    try:
        reindex_material(material_id)
        flash("重新索引完成。", "ok")
    except Exception as exc:
        flash(f"重新索引失败：{exc}", "error")
    return redirect(url_for("course_detail", course_id=m["course_id"]))


# ---------------------------------------------------------------------------
# RAG 问答
# ---------------------------------------------------------------------------
@app.route("/courses/<int:course_id>/ask", methods=["GET", "POST"])
@login_required
def ask(course_id):
    user = current_user()
    try:
        course, _, _ = course_access(course_id)
    except BusinessError as exc:
        abort(403, description=str(exc))

    answer, hits, used_llm, latency = None, [], False, 0
    question = ""

    if request.method == "POST":
        question = request.form.get("question", "").strip()
        if len(question) < 2:
            flash("请输入完整的问题。", "error")
        else:
            start = time.time()
            try:
                raw_hits = rag.search(course_id, user["id"], question)
            except Exception as exc:
                flash(f"检索失败：{exc}", "error")
                raw_hits = []

            hits = enrich_hits(raw_hits, course_id, user["id"])
            answer, used_llm = rag.generate_answer(question, hits)
            latency = int((time.time() - start) * 1000)

            with db.transaction() as cur:
                cur.execute(
                    """INSERT INTO qa_logs (user_id, course_id, question, answer, hit_chunk_ids, used_llm, latency_ms)
                       VALUES (%s,%s,%s,%s,%s,%s,%s)""",
                    (user["id"], course_id, question, answer,
                     ",".join(str(h["chunk_id"]) for h in hits)[:500],
                     1 if used_llm else 0, latency),
                )

    with db.query() as cur:
        cur.execute(
            """SELECT q.*, u.real_name FROM qa_logs q JOIN users u ON u.id=q.user_id
               WHERE q.course_id=%s AND q.user_id=%s ORDER BY q.id DESC LIMIT 5""",
            (course_id, user["id"]),
        )
        history = cur.fetchall()

    return render_template(
        "ask.html", course=course, question=question, answer=answer, hits=hits,
        used_llm=used_llm, latency=latency, history=history,
        llm_configured=bool(Config.LLM_API_KEY),
    )


def enrich_hits(raw_hits, course_id, user_id):
    """把向量命中回查业务库，补齐《资料名》、上传者等结构化信息，并做二次权限校验。"""
    if not raw_hits:
        return []
    ids = [h["chunk_id"] for h in raw_hits]
    placeholders = ",".join(["%s"] * len(ids))
    with db.query() as cur:
        cur.execute(
            f"""SELECT ch.id AS chunk_id, ch.chunk_index, ch.content, ch.material_id,
                       m.title, m.visibility, m.owner_id, m.course_id,
                       u.real_name AS owner_name, u.role AS owner_role
                FROM chunks ch
                JOIN materials m ON m.id = ch.material_id
                JOIN users u ON u.id = m.owner_id
                WHERE ch.id IN ({placeholders})""",
            ids,
        )
        rows = {r["chunk_id"]: r for r in cur.fetchall()}

    out = []
    for hit in raw_hits:
        row = rows.get(hit["chunk_id"])
        if not row:
            continue  # 业务库已删除 → 该片段不再展示
        allowed = (
            row["course_id"] == course_id
            and (row["visibility"] == "public" or row["owner_id"] == user_id)
        )
        if not allowed:
            continue  # 二次兜底：教师与学生同一规则，即使向量库元数据过期也不越权引用
        hit["material_title"] = row["title"]
        hit["owner_name"] = row["owner_name"]
        hit["owner_role"] = row["owner_role"]
        hit["visibility"] = row["visibility"]
        hit["metadata"] = dict(hit["metadata"], material_title=row["title"], chunk_index=row["chunk_index"])
        out.append(hit)
    return out


# ---------------------------------------------------------------------------
# 统计
# ---------------------------------------------------------------------------
@app.route("/stats")
@login_required
def stats():
    user = current_user()
    with db.query() as cur:
        # 多表 JOIN + 聚合：课程 - 教师 - 资料 - 分块
        cur.execute(
            """SELECT c.id, c.course_code, c.name, c.term, c.capacity, c.enrolled_count,
                      u.real_name AS teacher_name,
                      COUNT(DISTINCT m.id) AS material_cnt,
                      COUNT(DISTINCT ch.id) AS chunk_cnt,
                      COALESCE(COUNT(DISTINCT CASE WHEN m.visibility='public' THEN m.id END), 0) AS public_cnt
               FROM courses c
               JOIN users u ON u.id = c.teacher_id
               LEFT JOIN materials m ON m.course_id = c.id
               LEFT JOIN chunks ch ON ch.material_id = m.id
               GROUP BY c.id, c.course_code, c.name, c.term, c.capacity, c.enrolled_count, u.real_name
               ORDER BY material_cnt DESC, c.id""",
        )
        course_stats = cur.fetchall()

        # 条件聚合：每门课的选课人数与剩余名额
        cur.execute(
            """SELECT c.name, c.capacity,
                      COUNT(e.id) AS active_cnt,
                      c.capacity - COUNT(e.id) AS remain
               FROM courses c
               LEFT JOIN enrollments e ON e.course_id=c.id AND e.status='active'
               GROUP BY c.id, c.name, c.capacity
               HAVING active_cnt >= 1
               ORDER BY active_cnt DESC""",
        )
        enroll_stats = cur.fetchall()

        # 选课数超过 1 门的学生（HAVING 过滤）
        cur.execute(
            """SELECT u.real_name, u.student_no, COUNT(*) AS course_cnt
               FROM enrollments e JOIN users u ON u.id=e.student_id
               WHERE e.status='active'
               GROUP BY u.id, u.real_name, u.student_no
               HAVING COUNT(*) >= 1
               ORDER BY course_cnt DESC, u.id""",
        )
        student_stats = cur.fetchall()

        if user["role"] == "teacher":
            cur.execute(
                """SELECT COUNT(*) AS qa_cnt, COALESCE(AVG(latency_ms),0) AS avg_latency,
                          COALESCE(SUM(used_llm),0) AS llm_cnt
                   FROM qa_logs q JOIN courses c ON c.id=q.course_id WHERE c.teacher_id=%s""",
                (user["id"],),
            )
        else:
            cur.execute(
                """SELECT COUNT(*) AS qa_cnt, COALESCE(AVG(latency_ms),0) AS avg_latency,
                          COALESCE(SUM(used_llm),0) AS llm_cnt
                   FROM qa_logs WHERE user_id=%s""",
                (user["id"],),
            )
        qa_stat = cur.fetchone()

    try:
        vector_cnt = rag.get_collection().count()
    except Exception:
        vector_cnt = -1

    return render_template(
        "stats.html", course_stats=course_stats, enroll_stats=enroll_stats,
        student_stats=student_stats, qa_stat=qa_stat, vector_cnt=vector_cnt,
    )


# ---------------------------------------------------------------------------
# 健康检查与错误处理
# ---------------------------------------------------------------------------
@app.route("/health")
def health():
    info = {"mysql": "ok", "seekdb": "ok", "collection": Config.COLLECTION}
    try:
        with db.query() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM users")
            info["users"] = cur.fetchone()["n"]
    except Exception as exc:
        info["mysql"] = f"error: {exc}"
    try:
        info["vectors"] = rag.get_collection().count()
    except Exception as exc:
        info["seekdb"] = f"error: {exc}"
    return jsonify(info)


@app.errorhandler(403)
def forbidden(err):
    return render_template("error.html", code=403, message=err.description or "无权访问该资源。"), 403


@app.errorhandler(404)
def not_found(err):
    return render_template("error.html", code=404, message=err.description or "页面不存在。"), 404


@app.errorhandler(413)
def too_large(err):
    return render_template("error.html", code=413,
                           message=f"上传文件超过 {Config.MAX_UPLOAD_MB} MB 限制。"), 413


@app.errorhandler(500)
def server_error(err):
    return render_template("error.html", code=500, message="服务器内部错误，请查看后台日志。"), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
