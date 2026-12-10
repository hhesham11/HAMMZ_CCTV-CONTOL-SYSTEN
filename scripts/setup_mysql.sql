-- Run as MySQL root. Reuses the existing campus@localhost account.
-- This does not modify or drop the original campus_sentinel database.
CREATE DATABASE IF NOT EXISTS campus_ai CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
GRANT ALL PRIVILEGES ON campus_ai.* TO 'campus'@'localhost';
