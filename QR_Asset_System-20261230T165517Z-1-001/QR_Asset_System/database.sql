CREATE DATABASE IF NOT EXISTS qr_asset_system
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE qr_asset_system;

CREATE TABLE IF NOT EXISTS users (
  id INT AUTO_INCREMENT PRIMARY KEY,
  username VARCHAR(80) NOT NULL UNIQUE,
  password_hash VARCHAR(255) NOT NULL,
  full_name VARCHAR(150) NOT NULL,
  role ENUM('admin','staff') NOT NULL DEFAULT 'staff',
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS categories (
  id INT AUTO_INCREMENT PRIMARY KEY,
  name VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS devices (
  id INT AUTO_INCREMENT PRIMARY KEY,
  asset_code VARCHAR(40) NOT NULL UNIQUE,
  name VARCHAR(180) NOT NULL,
  category_id INT,
  brand VARCHAR(100),
  model VARCHAR(100),
  serial_number VARCHAR(120),
  location VARCHAR(180),
  responsible_person VARCHAR(150),
  purchase_date DATE,
  status ENUM('available','borrowed','repair','retired') NOT NULL DEFAULT 'available',
  qr_token CHAR(36) NOT NULL UNIQUE,
  notes TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT fk_device_category FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS borrow_records (
  id INT AUTO_INCREMENT PRIMARY KEY,
  device_id INT NOT NULL,
  borrower_name VARCHAR(150) NOT NULL,
  borrower_contact VARCHAR(100),
  borrow_date DATE NOT NULL,
  due_date DATE,
  return_date DATE,
  note TEXT,
  created_by INT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_borrow_device FOREIGN KEY (device_id) REFERENCES devices(id),
  CONSTRAINT fk_borrow_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS repair_records (
  id INT AUTO_INCREMENT PRIMARY KEY,
  device_id INT NOT NULL,
  problem TEXT NOT NULL,
  repair_detail TEXT,
  reported_date DATE NOT NULL,
  completed_date DATE,
  cost DECIMAL(10,2) DEFAULT 0,
  status ENUM('pending','in_progress','completed') NOT NULL DEFAULT 'pending',
  created_by INT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_repair_device FOREIGN KEY (device_id) REFERENCES devices(id),
  CONSTRAINT fk_repair_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

INSERT IGNORE INTO categories(name) VALUES
('คอมพิวเตอร์'),('โน้ตบุ๊ก'),('เครื่องพิมพ์'),('โปรเจกเตอร์'),('อุปกรณ์เครือข่าย'),('อุปกรณ์อื่น ๆ');
