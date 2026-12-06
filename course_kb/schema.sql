-- 智能课程管理与学习知识库系统 —— 业务库结构（MySQL 8.0）
-- 6 张业务表：用户 / 课程 / 选课 / 资料 / 文档分块 / 问答记录
-- 分块表与向量库通过 chunks.id（= SeekDB 中的向量主键）关联

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS users (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    username      VARCHAR(50)  NOT NULL UNIQUE COMMENT '登录名',
    password_hash VARCHAR(255) NOT NULL          COMMENT 'PBKDF2 哈希',
    role          ENUM('teacher','student') NOT NULL COMMENT '角色',
    real_name     VARCHAR(50)  NOT NULL,
    student_no    VARCHAR(30)  DEFAULT NULL      COMMENT '教师为空',
    email         VARCHAR(100) DEFAULT NULL,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_users_role (role)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户（教师/学生两类角色）';

CREATE TABLE IF NOT EXISTS courses (
    id             INT AUTO_INCREMENT PRIMARY KEY,
    course_code    VARCHAR(30)  NOT NULL UNIQUE,
    name           VARCHAR(100) NOT NULL,
    teacher_id     INT          NOT NULL COMMENT '授课教师',
    term           VARCHAR(30)  NOT NULL,
    capacity       INT          NOT NULL DEFAULT 50 COMMENT '课程容量',
    enrolled_count INT          NOT NULL DEFAULT 0  COMMENT '已选人数，与选课表在同一事务内维护',
    description    TEXT,
    created_at     DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_course_teacher FOREIGN KEY (teacher_id) REFERENCES users(id),
    KEY idx_courses_teacher (teacher_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='课程';

CREATE TABLE IF NOT EXISTS enrollments (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    course_id  INT NOT NULL,
    student_id INT NOT NULL,
    status     ENUM('active','dropped') NOT NULL DEFAULT 'active',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_enroll_course  FOREIGN KEY (course_id)  REFERENCES courses(id) ON DELETE CASCADE,
    CONSTRAINT fk_enroll_student FOREIGN KEY (student_id) REFERENCES users(id)   ON DELETE CASCADE,
    UNIQUE KEY uk_course_student (course_id, student_id),
    KEY idx_enroll_student (student_id),
    KEY idx_enroll_course_status (course_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='选课记录';

CREATE TABLE IF NOT EXISTS materials (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    course_id    INT          NOT NULL,
    owner_id     INT          NOT NULL COMMENT '上传者：教师=公共资料，学生=个人资料',
    title        VARCHAR(200) NOT NULL,
    filename     VARCHAR(255) NOT NULL,
    stored_path  VARCHAR(500) NOT NULL,
    file_type    VARCHAR(20)  NOT NULL,
    size_bytes   INT          NOT NULL,
    visibility   ENUM('public','private') NOT NULL DEFAULT 'private',
    index_status ENUM('pending','ready','failed') NOT NULL DEFAULT 'pending',
    chunk_count  INT          NOT NULL DEFAULT 0,
    uploaded_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_mat_course FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE,
    CONSTRAINT fk_mat_owner  FOREIGN KEY (owner_id)  REFERENCES users(id),
    KEY idx_mat_course (course_id),
    KEY idx_mat_owner (owner_id),
    KEY idx_mat_visibility (visibility)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='教学资料（课件/笔记）';

CREATE TABLE IF NOT EXISTS chunks (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    material_id INT NOT NULL,
    chunk_index INT NOT NULL,
    content     TEXT NOT NULL,
    char_len    INT  NOT NULL DEFAULT 0,
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_chunk_material FOREIGN KEY (material_id) REFERENCES materials(id) ON DELETE CASCADE,
    UNIQUE KEY uk_material_chunk (material_id, chunk_index),
    KEY idx_chunks_material (material_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='文档分块，id 与向量库主键一一对应';

CREATE TABLE IF NOT EXISTS qa_logs (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    user_id       INT NOT NULL,
    course_id     INT NOT NULL,
    question      TEXT NOT NULL,
    answer        MEDIUMTEXT,
    hit_chunk_ids VARCHAR(500) DEFAULT NULL COMMENT '命中的分块 id，逗号分隔',
    used_llm      TINYINT(1) NOT NULL DEFAULT 0,
    latency_ms    INT NOT NULL DEFAULT 0,
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_qa_user   FOREIGN KEY (user_id)   REFERENCES users(id)   ON DELETE CASCADE,
    CONSTRAINT fk_qa_course FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE,
    KEY idx_qa_user (user_id),
    KEY idx_qa_course (course_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='RAG 问答记录';
