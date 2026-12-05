CREATE DATABASE edu;
\c edu

CREATE TABLE roles (
  id SERIAL PRIMARY KEY,
  role_name TEXT UNIQUE NOT NULL,
  permissions TEXT NOT NULL
);
INSERT INTO roles (role_name, permissions) VALUES
  ('admin','all'),
  ('teacher','upload,edit,view'),
  ('student','view,download');

CREATE TABLE users (
  id SERIAL PRIMARY KEY,
  name TEXT NOT NULL,
  email TEXT,
  tg_chat_id BIGINT UNIQUE,
  role_id INT REFERENCES roles(id) DEFAULT 3
);
INSERT INTO users (name, email, role_id) VALUES ('Преподаватель','teacher@edu.local',2);

CREATE TABLE files (
  id SERIAL PRIMARY KEY,
  filename TEXT NOT NULL,
  cloud_path TEXT NOT NULL,
  owner_id INT REFERENCES users(id),
  upload_date TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE file_metadata (
  file_id INT PRIMARY KEY REFERENCES files(id) ON DELETE CASCADE,
  subject TEXT,
  tags TEXT,
  description TEXT
);

CREATE TABLE access_logs (
  log_id SERIAL PRIMARY KEY,
  user_id INT REFERENCES users(id),
  file_id INT REFERENCES files(id) ON DELETE SET NULL,
  action TEXT NOT NULL,
  ts TIMESTAMPTZ DEFAULT now()
);
