"""MySQL 访问层：连接、游标、事务上下文与建库初始化。"""
import os
from contextlib import contextmanager

import pymysql

from config import Config


def get_conn():
    """建立一条新连接（自动提交关闭，事务由调用方控制）。"""
    return pymysql.connect(
        host=Config.MYSQL_HOST,
        port=Config.MYSQL_PORT,
        user=Config.MYSQL_USER,
        password=Config.MYSQL_PASSWORD,
        database=Config.MYSQL_DB,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        connect_timeout=5,
    )


@contextmanager
def query():
    """只读查询：失败回滚，成功后关闭连接。"""
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            yield cur
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def transaction():
    """写事务：正常结束提交，异常整体回滚。"""
    conn = get_conn()
    try:
        conn.begin()
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema():
    """执行 schema.sql，创建全部业务表（幂等）。"""
    schema_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
    with open(schema_path, "r", encoding="utf-8") as f:
        sql_text = f.read()

    # 简单按分号切分（schema 中没有存储过程，安全）
    statements = [s.strip() for s in sql_text.split(";") if s.strip() and not s.strip().startswith("--")]

    conn = get_conn()
    try:
        with conn.cursor() as cur:
            for stmt in statements:
                cur.execute(stmt)
        conn.commit()
    finally:
        conn.close()
    return len(statements)
