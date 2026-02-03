import os
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
                            QLabel, QPushButton, QProgressBar, QFileDialog, QMessageBox, 
                            QFrame, QGroupBox, QGridLayout, QInputDialog)
from PyQt5.QtCore import Qt, QThread, pyqtSignal, QTimer, QMutex
from PyQt5.QtGui import QFont, QColor, QPalette

class StatusChecker(QThread):
    status_updated = pyqtSignal(dict)
    finished = pyqtSignal()

    def __init__(self, target_ips, port=5000):
        super().__init__()
        self.target_ips = target_ips
        self.port = port
        self.running = True
        self.mutex = QMutex()

    def run(self):
        while self.running:
            try:
                statuses = {}
                
                with ThreadPoolExecutor(max_workers=len(self.target_ips)) as executor:
                    future_to_ip = {
                        executor.submit(self.check_single_status, ip): ip 
                        for ip in self.target_ips
                    }
                    
                    for future in as_completed(future_to_ip):
                        ip = future_to_ip[future]
                        try:
                            status = future.result(timeout=2)
                            statuses[ip] = status
                        except:
                            statuses[ip] = 'offline'
                
                if self.running:
                    self.status_updated.emit(statuses)
                
                time.sleep(3)
                
            except Exception as e:
                print(f"Ошибка в StatusChecker: {e}")
                time.sleep(3)
        
        self.finished.emit()

    def check_single_status(self, ip):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(1)
                s.connect((ip, self.port))
                response = s.recv(1024)
                if response == b"AUTH_SUCCESS":
                    return 'online'
                else:
                    return 'auth_failed'
        except ConnectionRefusedError:
            return 'refused'
        except socket.timeout:
            return 'timeout'
        except Exception:
            return 'offline'

class FileTransferThread(QThread):
    progress_updated = pyqtSignal(int, str)
    transfer_complete = pyqtSignal(str, str)
    error_occurred = pyqtSignal(str, str)
    finished = pyqtSignal()

    def __init__(self, file_path, target_ip, port=5000):
        super().__init__()
        self.file_path = file_path
        self.target_ip = target_ip
        self.port = port
        self.running = True

    def run(self):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(30)
                s.connect((self.target_ip, self.port))
                
                auth_response = s.recv(1024)
                if auth_response != b"AUTH_SUCCESS":
                    self.error_occurred.emit(self.target_ip, f"Ошибка авторизации: {auth_response}")
                    return
                
                filename = os.path.basename(self.file_path)
                s.sendall(f"DOWNLOAD:{filename}".encode('utf-8'))
                
                response = s.recv(1024)
                if response == b"NOT_A_VIDEO_FILE":
                    self.error_occurred.emit(self.target_ip, "❌ Файл не является видеофайлом")
                    return
                elif response != b"READY":
                    self.error_occurred.emit(self.target_ip, f"Сервер не готов: {response}")
                    return
                
                file_size = os.path.getsize(self.file_path)
                sent_bytes = 0
                
                with open(self.file_path, 'rb') as f:
                    while self.running:
                        data = f.read(65536)
                        if not data:
                            break
                        s.sendall(data)
                        sent_bytes += len(data)
                        progress = int((sent_bytes / file_size) * 100)
                        self.progress_updated.emit(progress, self.target_ip)
                
                if not self.running:
                    return
                
                s.sendall(b"TRANSFER_COMPLETE")
                response = s.recv(1024)
                
                if response == b"TRANSFER_COMPLETE":
                    self.transfer_complete.emit(self.target_ip, filename)
                else:
                    self.error_occurred.emit(self.target_ip, f"Ошибка передачи: {response}")
                    
        except socket.timeout:
            self.error_occurred.emit(self.target_ip, "Таймаут соединения")
        except ConnectionRefusedError:
            self.error_occurred.emit(self.target_ip, "Подключение отклонено")
        except Exception as e:
            if self.running:
                self.error_occurred.emit(self.target_ip, f"Ошибка: {str(e)}")
        
        self.finished.emit()

    def stop(self):
        self.running = False

class PowerControlThread(QThread):
    operation_complete = pyqtSignal(str, str)
    error_occurred = pyqtSignal(str, str)
    finished = pyqtSignal()

    def __init__(self, target_ip, command, port=5000):
        super().__init__()
        self.target_ip = target_ip
        self.command = command
        self.port = port
        self.running = True

    def run(self):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(10)
                s.connect((self.target_ip, self.port))
                
                if not self.running:
                    return
                    
                auth_response = s.recv(1024)
                if auth_response != b"AUTH_SUCCESS":
                    self.error_occurred.emit(self.target_ip, "Ошибка авторизации")
                    return
                
                s.sendall(self.command.encode('utf-8'))
                response = s.recv(1024).decode('utf-8')
                self.operation_complete.emit(self.target_ip, response)
                
        except socket.timeout:
            self.error_occurred.emit(self.target_ip, "Таймаут соединения")
        except ConnectionRefusedError:
            self.error_occurred.emit(self.target_ip, "Подключение отклонено")
        except Exception as e:
            if self.running:
                self.error_occurred.emit(self.target_ip, f"Ошибка: {str(e)}")
        
        self.finished.emit()

    def stop(self):
        self.running = False

class MediaControlThread(QThread):
    operation_complete = pyqtSignal(str, str)
    error_occurred = pyqtSignal(str, str)
    finished = pyqtSignal()

    def __init__(self, target_ip, command, port=5000):
        super().__init__()
        self.target_ip = target_ip
        self.command = command
        self.port = port
        self.running = True

    def run(self):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(5)
                s.connect((self.target_ip, self.port))
                
                if not self.running:
                    return
                    
                auth_response = s.recv(1024)
                if auth_response != b"AUTH_SUCCESS":
                    self.error_occurred.emit(self.target_ip, "Ошибка авторизации")
                    return
                
                s.sendall(self.command.encode('utf-8'))
                response = s.recv(1024).decode('utf-8')
                self.operation_complete.emit(self.target_ip, response)
                
        except Exception as e:
            if self.running:
                self.error_occurred.emit(self.target_ip, f"Ошибка: {str(e)}")
        
        self.finished.emit()

    def stop(self):
        self.running = False

class ComputerControlApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Управление медиа-пилонами - Университет НЛМК")
        self.setGeometry(50, 50, 1300, 900)  # Увеличил ширину для новых кнопок
        
        # Обновленные IP-адреса пилонов
        self.target_ips = [
            "10.119.135.156", "10.119.135.157", "10.119.135.52",
            "10.119.135.58", "10.119.135.158", "10.119.135.59"
        ]
        self.port = 5000
        
        # Состояние компьютеров
        self.computers = {ip: {'status': 'offline', 'file': None, 'running': False} 
                         for ip in self.target_ips}
        
        # Текущий файл
        self.current_file = None
        
        # Активные потоки
        self.active_transfers = {}
        self.media_threads = []
        self.power_threads = []
        
        # Разрешенные расширения видеофайлов
        self.video_extensions = "Видео файлы (*.mp4 *.avi *.mov *.mkv *.wmv *.flv *.webm *.m4v)"
        
        # Инициализация UI
        self.init_ui()
        
        # Запуск проверки статусов
        self.status_checker = StatusChecker(self.target_ips, self.port)
        self.status_checker.status_updated.connect(self.on_status_updated)
        self.status_checker.finished.connect(self.on_status_checker_finished)
        self.status_checker.start()

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        main_layout = QVBoxLayout(central_widget)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(15)
        
        # Заголовок
        title_label = QLabel("Университет НЛМК - Управление медиа-пилонами")
        title_label.setFont(QFont('Arial', 16, QFont.Bold))
        title_label.setStyleSheet("""
            color: #2c3e50; 
            padding: 15px; 
            border-bottom: 3px solid #3498db;
            background: #ecf0f1;
            border-radius: 5px;
        """)
        title_label.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(title_label)
        
        # Группа пилонов
        pillars_group = QGroupBox("Медиа-пилоны")
        pillars_group.setFont(QFont('Arial', 12, QFont.Bold))
        pillars_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                border: 2px solid #3498db;
                border-radius: 8px;
                margin-top: 12px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        
        pillars_layout = QGridLayout(pillars_group)
        pillars_layout.setSpacing(15)
        pillars_layout.setContentsMargins(15, 20, 15, 15)
        
        self.pillar_widgets = {}
        
        for i, ip in enumerate(self.target_ips):
            pillar_widget = self.create_pillar_widget(ip)
            row = i // 3
            col = i % 3
            pillars_layout.addWidget(pillar_widget, row, col)
            self.pillar_widgets[ip] = pillar_widget
        
        main_layout.addWidget(pillars_group)
        
        # Группа управления питанием
        power_group = QGroupBox("Управление питанием")
        power_group.setFont(QFont('Arial', 12, QFont.Bold))
        power_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                border: 2px solid #e74c3c;
                border-radius: 8px;
                margin-top: 12px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        power_layout = QHBoxLayout(power_group)
        power_layout.setSpacing(15)
        power_layout.setContentsMargins(15, 20, 15, 15)
        
        self.shutdown_all_btn = QPushButton("⏻ Выключить все онлайн")
        self.shutdown_all_btn.setFont(QFont('Arial', 11, QFont.Bold))
        self.shutdown_all_btn.setStyleSheet(self.get_button_style("#e74c3c", "#c0392b", size="large"))
        self.shutdown_all_btn.clicked.connect(self.shutdown_all_computers)
        self.shutdown_all_btn.setMinimumHeight(45)
        
        self.reboot_all_btn = QPushButton("↻ Перезагрузить все онлайн")
        self.reboot_all_btn.setFont(QFont('Arial', 11, QFont.Bold))
        self.reboot_all_btn.setStyleSheet(self.get_button_style("#f39c12", "#e67e22", size="large"))
        self.reboot_all_btn.clicked.connect(self.reboot_all_computers)
        self.reboot_all_btn.setMinimumHeight(45)
        
        self.cancel_all_btn = QPushButton("❌ Отменить выключение всех")
        self.cancel_all_btn.setFont(QFont('Arial', 11, QFont.Bold))
        self.cancel_all_btn.setStyleSheet(self.get_button_style("#95a5a6", "#7f8c8d", size="large"))
        self.cancel_all_btn.clicked.connect(self.cancel_all_shutdowns)
        self.cancel_all_btn.setMinimumHeight(45)
        
        power_layout.addWidget(self.shutdown_all_btn)
        power_layout.addWidget(self.reboot_all_btn)
        power_layout.addWidget(self.cancel_all_btn)
        
        main_layout.addWidget(power_group)
        
        # Группа управления медиа
        control_group = QGroupBox("Управление медиа")
        control_group.setFont(QFont('Arial', 12, QFont.Bold))
        control_group.setStyleSheet("""
            QGroupBox {
                font-weight: bold;
                border: 2px solid #2ecc71;
                border-radius: 8px;
                margin-top: 12px;
                padding-top: 10px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px 0 5px;
            }
        """)
        control_layout = QVBoxLayout(control_group)
        control_layout.setSpacing(15)
        control_layout.setContentsMargins(15, 20, 15, 15)
        
        # Выбор файла
        file_layout = QHBoxLayout()
        file_layout.setSpacing(15)
        
        self.select_btn = QPushButton("📁 Выбрать видеофайл")
        self.select_btn.setFont(QFont('Arial', 11, QFont.Bold))
        self.select_btn.setStyleSheet(self.get_button_style("#3498db", "#2980b9", size="large"))
        self.select_btn.clicked.connect(self.select_file)
        self.select_btn.setMinimumHeight(45)
        
        self.file_label = QLabel("Файл не выбран")
        self.file_label.setFont(QFont('Arial', 11))
        self.file_label.setStyleSheet("""
            color: #7f8c8d; 
            padding: 10px;
            background: #f8f9fa;
            border: 2px solid #bdc3c7;
            border-radius: 5px;
            min-height: 25px;
        """)
        
        file_layout.addWidget(self.select_btn)
        file_layout.addWidget(self.file_label)
        file_layout.addStretch()
        control_layout.addLayout(file_layout)
        
        # Кнопки массового управления медиа
        mass_buttons_layout = QHBoxLayout()
        mass_buttons_layout.setSpacing(15)
        
        self.upload_all_btn = QPushButton("⬆️ Загрузить на все онлайн")
        self.upload_all_btn.setFont(QFont('Arial', 11, QFont.Bold))
        self.upload_all_btn.setStyleSheet(self.get_button_style("#2ecc71", "#27ae60", size="large"))
        self.upload_all_btn.clicked.connect(self.upload_to_all_online)
        self.upload_all_btn.setMinimumHeight(45)
        
        self.start_all_btn = QPushButton("▶️ Запустить на всех")
        self.start_all_btn.setFont(QFont('Arial', 11, QFont.Bold))
        self.start_all_btn.setStyleSheet(self.get_button_style("#3498db", "#2980b9", size="large"))
        self.start_all_btn.clicked.connect(self.start_all_videos)
        self.start_all_btn.setMinimumHeight(45)
        
        self.stop_all_btn = QPushButton("⏹️ Остановить на всех")
        self.stop_all_btn.setFont(QFont('Arial', 11, QFont.Bold))
        self.stop_all_btn.setStyleSheet(self.get_button_style("#e74c3c", "#c0392b", size="large"))
        self.stop_all_btn.clicked.connect(self.stop_all_videos)
        self.stop_all_btn.setMinimumHeight(45)
        
        mass_buttons_layout.addWidget(self.upload_all_btn)
        mass_buttons_layout.addWidget(self.start_all_btn)
        mass_buttons_layout.addWidget(self.stop_all_btn)
        
        control_layout.addLayout(mass_buttons_layout)
        
        # Прогресс-бары
        self.progress_bars = {}
        progress_layout = QGridLayout()
        progress_layout.setSpacing(10)
        progress_layout.setContentsMargins(5, 10, 5, 5)
        
        for i, ip in enumerate(self.target_ips):
            progress_label = QLabel(f"{ip}:")
            progress_label.setFont(QFont('Arial', 10, QFont.Bold))
            progress_label.setStyleSheet("color: #2c3e50; padding: 5px;")
            
            progress_bar = QProgressBar()
            progress_bar.setFont(QFont('Arial', 9))
            progress_bar.setStyleSheet("""
                QProgressBar {
                    border: 2px solid #bdc3c7;
                    border-radius: 5px;
                    text-align: center;
                    background: white;
                    height: 25px;
                    font-weight: bold;
                }
                QProgressBar::chunk {
                    background-color: #3498db;
                    border-radius: 3px;
                }
            """)
            progress_bar.setVisible(False)
            progress_bar.setTextVisible(True)
            
            row = i // 3
            col = (i % 3) * 2
            progress_layout.addWidget(progress_label, row, col)
            progress_layout.addWidget(progress_bar, row, col + 1)
            
            self.progress_bars[ip] = progress_bar
        
        control_layout.addLayout(progress_layout)
        main_layout.addWidget(control_group)
        
        # Статус бар
        self.status_bar = QLabel("🟢 Готов к работе")
        self.status_bar.setFont(QFont('Arial', 10, QFont.Bold))
        self.status_bar.setStyleSheet("""
            QLabel {
                color: #2c3e50;
                border-top: 3px solid #bdc3c7;
                padding: 12px;
                background: #ecf0f1;
                border-radius: 5px;
                min-height: 30px;
            }
        """)
        self.status_bar.setAlignment(Qt.AlignCenter)
        main_layout.addWidget(self.status_bar)

    def create_pillar_widget(self, ip):
        frame = QFrame()
        frame.setFrameStyle(QFrame.Box)
        frame.setStyleSheet("""
            QFrame {
                background: white;
                border: 3px solid #bdc3c7;
                border-radius: 8px;
                padding: 15px;
                margin: 5px;
                min-height: 200px;  /* Увеличил высоту для новых кнопок */
            }
        """)
        
        layout = QVBoxLayout(frame)
        layout.setSpacing(12)
        layout.setContentsMargins(10, 10, 10, 10)
        
        status_layout = QHBoxLayout()
        status_layout.setSpacing(10)
        
        ip_label = QLabel(f"📺 {ip}")
        ip_label.setFont(QFont('Arial', 11, QFont.Bold))
        ip_label.setStyleSheet("color: #2c3e50; padding: 3px;")
        
        self.status_label = QLabel("●")
        self.status_label.setFont(QFont('Arial', 14, QFont.Bold))
        self.status_label.setStyleSheet("color: #e74c3c; padding: 3px;")
        
        status_layout.addWidget(ip_label)
        status_layout.addStretch()
        status_layout.addWidget(self.status_label)
        layout.addLayout(status_layout)
        
        self.file_info_label = QLabel("📄 Файл: нет")
        self.file_info_label.setFont(QFont('Arial', 10))
        self.file_info_label.setStyleSheet("""
            color: #7f8c8d; 
            padding: 5px;
            background: #f8f9fa;
            border: 1px solid #ecf0f1;
            border-radius: 3px;
        """)
        self.file_info_label.setObjectName(f"info_{ip}")
        layout.addWidget(self.file_info_label)
        
        # Кнопки управления медиа
        media_buttons_layout = QHBoxLayout()
        media_buttons_layout.setSpacing(8)
        
        upload_btn = QPushButton("⬆️ Загрузить")
        upload_btn.setFont(QFont('Arial', 10, QFont.Bold))
        upload_btn.setStyleSheet(self.get_small_button_style("#3498db", "#2980b9"))
        upload_btn.clicked.connect(lambda: self.upload_to_computer(ip))
        upload_btn.setMinimumHeight(35)
        
        play_btn = QPushButton("▶️ Старт")
        play_btn.setFont(QFont('Arial', 10, QFont.Bold))
        play_btn.setStyleSheet(self.get_small_button_style("#2ecc71", "#27ae60"))
        play_btn.clicked.connect(lambda: self.start_video(ip))
        play_btn.setMinimumHeight(35)
        
        stop_btn = QPushButton("⏹️ Стоп")
        stop_btn.setFont(QFont('Arial', 10, QFont.Bold))
        stop_btn.setStyleSheet(self.get_small_button_style("#e74c3c", "#c0392b"))
        stop_btn.clicked.connect(lambda: self.stop_video(ip))
        stop_btn.setMinimumHeight(35)
        
        media_buttons_layout.addWidget(upload_btn)
        media_buttons_layout.addWidget(play_btn)
        media_buttons_layout.addWidget(stop_btn)
        
        layout.addLayout(media_buttons_layout)
        
        # Кнопки управления питанием
        power_buttons_layout = QHBoxLayout()
        power_buttons_layout.setSpacing(8)
        
        shutdown_btn = QPushButton("⏻ Выкл")
        shutdown_btn.setFont(QFont('Arial', 10, QFont.Bold))
        shutdown_btn.setStyleSheet(self.get_small_button_style("#e74c3c", "#c0392b"))
        shutdown_btn.clicked.connect(lambda: self.shutdown_computer(ip))
        shutdown_btn.setMinimumHeight(35)
        
        reboot_btn = QPushButton("↻ Перезагр")
        reboot_btn.setFont(QFont('Arial', 10, QFont.Bold))
        reboot_btn.setStyleSheet(self.get_small_button_style("#f39c12", "#e67e22"))
        reboot_btn.clicked.connect(lambda: self.reboot_computer(ip))
        reboot_btn.setMinimumHeight(35)
        
        cancel_btn = QPushButton("❌ Отмена")
        cancel_btn.setFont(QFont('Arial', 10, QFont.Bold))
        cancel_btn.setStyleSheet(self.get_small_button_style("#95a5a6", "#7f8c8d"))
        cancel_btn.clicked.connect(lambda: self.cancel_shutdown(ip))
        cancel_btn.setMinimumHeight(35)
        
        power_buttons_layout.addWidget(shutdown_btn)
        power_buttons_layout.addWidget(reboot_btn)
        power_buttons_layout.addWidget(cancel_btn)
        
        layout.addLayout(power_buttons_layout)
        
        return frame

    def get_button_style(self, normal_color, hover_color, size="normal"):
        if size == "large":
            padding = "10px 20px"
            font_size = "12px"
            min_width = "120px"
        else:
            padding = "8px 16px"
            font_size = "11px"
            min_width = "80px"
            
        return f"""
            QPushButton {{
                background-color: {normal_color};
                color: white;
                border: 2px solid {normal_color};
                padding: {padding};
                border-radius: 6px;
                font-size: {font_size};
                min-width: {min_width};
            }}
            QPushButton:hover {{
                background-color: {hover_color};
                border-color: {hover_color};
            }}
            QPushButton:pressed {{
                background-color: {hover_color};
                border-color: {hover_color};
                padding: {padding};
            }}
            QPushButton:disabled {{
                background-color: #bdc3c7;
                border-color: #95a5a6;
                color: #7f8c8d;
            }}
        """

    def get_small_button_style(self, normal_color, hover_color):
        return f"""
            QPushButton {{
                background-color: {normal_color};
                color: white;
                border: 2px solid {normal_color};
                padding: 8px 12px;
                border-radius: 5px;
                font-size: 10px;
                min-width: 70px;
            }}
            QPushButton:hover {{
                background-color: {hover_color};
                border-color: {hover_color};
            }}
            QPushButton:pressed {{
                background-color: {hover_color};
                border-color: {hover_color};
                padding: 8px 12px;
            }}
        """

    def on_status_updated(self, statuses):
        for ip, status in statuses.items():
            self.computers[ip]['status'] = status
            self.update_pillar_status(ip, status)

    def update_pillar_status(self, ip, status):
        frame = self.pillar_widgets[ip]
        status_label = frame.findChild(QLabel)
        
        if status == 'online':
            frame.setStyleSheet("""
                QFrame {
                    background: white;
                    border: 3px solid #27ae60;
                    border-radius: 8px;
                    padding: 15px;
                    margin: 5px;
                }
            """)
            status_label.setStyleSheet("color: #27ae60; font-size: 16px; font-weight: bold; padding: 3px;")
            status_label.setText("●")
            status_label.setFont(QFont('Arial', 16, QFont.Bold))
        elif status == 'offline':
            frame.setStyleSheet("""
                QFrame {
                    background: white;
                    border: 3px solid #e74c3c;
                    border-radius: 8px;
                    padding: 15px;
                    margin: 5px;
                }
            """)
            status_label.setStyleSheet("color: #e74c3c; font-size: 16px; font-weight: bold; padding: 3px;")
            status_label.setText("●")
            status_label.setFont(QFont('Arial', 16, QFont.Bold))
        elif status == 'playing':
            frame.setStyleSheet("""
                QFrame {
                    background: white;
                    border: 3px solid #3498db;
                    border-radius: 8px;
                    padding: 15px;
                    margin: 5px;
                }
            """)
            status_label.setStyleSheet("color: #3498db; font-size: 16px; font-weight: bold; padding: 3px;")
            status_label.setText("▶")
            status_label.setFont(QFont('Arial', 16, QFont.Bold))

    def select_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, 
            "Выберите видеофайл", 
            "", 
            self.video_extensions + ";;Все файлы (*.*)"
        )
        
        if file_path:
            # Проверяем расширение файла
            _, ext = os.path.splitext(file_path.lower())
            allowed_exts = {'.mp4', '.avi', '.mov', '.mkv', '.wmv', '.flv', '.webm', '.m4v'}
            
            if ext not in allowed_exts:
                QMessageBox.warning(self, "Ошибка", 
                    "Выбранный файл не является видеофайлом.\n"
                    "Разрешены: " + ", ".join(allowed_exts))
                return
                
            self.current_file = file_path
            filename = os.path.basename(file_path)
            self.file_label.setText(f"📁 Выбран: {filename}")
            self.file_label.setStyleSheet("""
                color: #27ae60; 
                font-weight: bold;
                padding: 10px;
                background: #f8f9fa;
                border: 2px solid #27ae60;
                border-radius: 5px;
                min-height: 25px;
            """)
            self.status_bar.setText(f"✅ Выбран видеофайл: {filename}")

    def shutdown_computer(self, ip):
        if self.computers[ip]['status'] != 'online':
            QMessageBox.warning(self, "Ошибка", f"Пилон {ip} недоступен")
            return
        
        reply = QMessageBox.question(
            self, 
            'Подтверждение выключения',
            f'Вы уверены, что хотите выключить пилон {ip}?\n\n'
            f'Выключение произойдет через 5 секунд.',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.status_bar.setText(f"⏻ Выключение пилона {ip}...")
            power_thread = PowerControlThread(ip, "SHUTDOWN", self.port)
            power_thread.operation_complete.connect(self.on_power_control_complete)
            power_thread.error_occurred.connect(self.on_power_control_error)
            power_thread.finished.connect(lambda: self.on_power_thread_finished(power_thread))
            power_thread.start()
            self.power_threads.append(power_thread)

    def reboot_computer(self, ip):
        if self.computers[ip]['status'] != 'online':
            QMessageBox.warning(self, "Ошибка", f"Пилон {ip} недоступен")
            return
        
        reply = QMessageBox.question(
            self, 
            'Подтверждение перезагрузки',
            f'Вы уверены, что хотите перезагрузить пилон {ip}?\n\n'
            f'Перезагрузка произойдет через 5 секунд.',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.status_bar.setText(f"↻ Перезагрузка пилона {ip}...")
            power_thread = PowerControlThread(ip, "REBOOT", self.port)
            power_thread.operation_complete.connect(self.on_power_control_complete)
            power_thread.error_occurred.connect(self.on_power_control_error)
            power_thread.finished.connect(lambda: self.on_power_thread_finished(power_thread))
            power_thread.start()
            self.power_threads.append(power_thread)

    def cancel_shutdown(self, ip):
        if self.computers[ip]['status'] != 'online':
            return
        
        self.status_bar.setText(f"❌ Отмена выключения пилона {ip}...")
        power_thread = PowerControlThread(ip, "CANCEL_SHUTDOWN", self.port)
        power_thread.operation_complete.connect(self.on_power_control_complete)
        power_thread.error_occurred.connect(self.on_power_control_error)
        power_thread.finished.connect(lambda: self.on_power_thread_finished(power_thread))
        power_thread.start()
        self.power_threads.append(power_thread)

    def shutdown_all_computers(self):
        online_computers = [ip for ip in self.target_ips 
                          if self.computers[ip]['status'] == 'online']
        
        if not online_computers:
            QMessageBox.warning(self, "Ошибка", "Нет доступных пилонов")
            return
        
        reply = QMessageBox.question(
            self, 
            'Подтверждение массового выключения',
            f'Вы уверены, что хотите выключить все онлайн пилоны ({len(online_computers)} шт.)?\n\n'
            f'Выключение произойдет через 5 секунд.',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.status_bar.setText(f"⏻ Выключение {len(online_computers)} пилонов...")
            for ip in online_computers:
                power_thread = PowerControlThread(ip, "SHUTDOWN", self.port)
                power_thread.operation_complete.connect(self.on_power_control_complete)
                power_thread.error_occurred.connect(self.on_power_control_error)
                power_thread.finished.connect(lambda: self.on_power_thread_finished(power_thread))
                power_thread.start()
                self.power_threads.append(power_thread)

    def reboot_all_computers(self):
        online_computers = [ip for ip in self.target_ips 
                          if self.computers[ip]['status'] == 'online']
        
        if not online_computers:
            QMessageBox.warning(self, "Ошибка", "Нет доступных пилонов")
            return
        
        reply = QMessageBox.question(
            self, 
            'Подтверждение массовой перезагрузки',
            f'Вы уверены, что хотите перезагрузить все онлайн пилоны ({len(online_computers)} шт.)?\n\n'
            f'Перезагрузка произойдет через 5 секунд.',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply == QMessageBox.Yes:
            self.status_bar.setText(f"↻ Перезагрузка {len(online_computers)} пилонов...")
            for ip in online_computers:
                power_thread = PowerControlThread(ip, "REBOOT", self.port)
                power_thread.operation_complete.connect(self.on_power_control_complete)
                power_thread.error_occurred.connect(self.on_power_control_error)
                power_thread.finished.connect(lambda: self.on_power_thread_finished(power_thread))
                power_thread.start()
                self.power_threads.append(power_thread)

    def cancel_all_shutdowns(self):
        online_computers = [ip for ip in self.target_ips 
                          if self.computers[ip]['status'] == 'online']
        
        if not online_computers:
            QMessageBox.warning(self, "Ошибка", "Нет доступных пилонов")
            return
        
        self.status_bar.setText(f"❌ Отмена выключения на {len(online_computers)} пилонах...")
        for ip in online_computers:
            power_thread = PowerControlThread(ip, "CANCEL_SHUTDOWN", self.port)
            power_thread.operation_complete.connect(self.on_power_control_complete)
            power_thread.error_occurred.connect(self.on_power_control_error)
            power_thread.finished.connect(lambda: self.on_power_thread_finished(power_thread))
            power_thread.start()
            self.power_threads.append(power_thread)

    def upload_to_computer(self, ip):
        if not self.current_file:
            QMessageBox.warning(self, "Ошибка", "Сначала выберите видеофайл")
            return
        
        if self.computers[ip]['status'] != 'online':
            QMessageBox.warning(self, "Ошибка", f"Пилон {ip} недоступен")
            return
        
        self.start_file_transfer(ip, self.current_file)

    def upload_to_all_online(self):
        if not self.current_file:
            QMessageBox.warning(self, "Ошибка", "Сначала выберите видеофайл")
            return
        
        online_computers = [ip for ip in self.target_ips 
                          if self.computers[ip]['status'] == 'online']
        
        if not online_computers:
            QMessageBox.warning(self, "Ошибка", "Нет доступных пилонов")
            return
        
        self.status_bar.setText(f"⬆️ Загрузка видео на {len(online_computers)} пилонов...")
        
        for ip in online_computers:
            self.start_file_transfer(ip, self.current_file)

    def start_file_transfer(self, ip, file_path):
        progress_bar = self.progress_bars[ip]
        progress_bar.setVisible(True)
        progress_bar.setValue(0)
        
        transfer_thread = FileTransferThread(file_path, ip, self.port)
        transfer_thread.progress_updated.connect(self.on_transfer_progress)
        transfer_thread.transfer_complete.connect(self.on_transfer_complete)
        transfer_thread.error_occurred.connect(self.on_transfer_error)
        transfer_thread.finished.connect(lambda: self.on_transfer_finished(ip))
        transfer_thread.start()
        
        self.active_transfers[ip] = transfer_thread

    def start_video(self, ip):
        if not self.computers[ip].get('file'):
            QMessageBox.warning(self, "Ошибка", f"На {ip} нет загруженного видеофайла")
            return
        
        if self.computers[ip]['status'] != 'online':
            QMessageBox.warning(self, "Ошибка", f"Пилон {ip} недоступен")
            return
        
        media_thread = MediaControlThread(ip, "PLAY", self.port)
        media_thread.operation_complete.connect(self.on_media_control_complete)
        media_thread.error_occurred.connect(self.on_media_control_error)
        media_thread.finished.connect(lambda: self.on_media_thread_finished(media_thread))
        media_thread.start()
        
        self.media_threads.append(media_thread)

    def stop_video(self, ip):
        if self.computers[ip]['status'] != 'online':
            return
        
        media_thread = MediaControlThread(ip, "STOP", self.port)
        media_thread.operation_complete.connect(self.on_media_control_complete)
        media_thread.error_occurred.connect(self.on_media_control_error)
        media_thread.finished.connect(lambda: self.on_media_thread_finished(media_thread))
        media_thread.start()
        
        self.media_threads.append(media_thread)

    def start_all_videos(self):
        online_computers_with_files = [ip for ip in self.target_ips 
                                     if self.computers[ip]['status'] == 'online' 
                                     and self.computers[ip].get('file')]
        
        if not online_computers_with_files:
            QMessageBox.warning(self, "Ошибка", "Нет пилонов с загруженными видеофайлами")
            return
        
        self.status_bar.setText(f"▶️ Запуск видео на {len(online_computers_with_files)} пилонах...")
        
        for ip in online_computers_with_files:
            self.start_video(ip)

    def stop_all_videos(self):
        online_computers = [ip for ip in self.target_ips 
                          if self.computers[ip]['status'] == 'online']
        
        self.status_bar.setText(f"⏹️ Остановка видео на {len(online_computers)} пилонах...")
        
        for ip in online_computers:
            self.stop_video(ip)

    def on_transfer_progress(self, progress, ip):
        progress_bar = self.progress_bars.get(ip)
        if progress_bar:
            progress_bar.setValue(progress)

    def on_transfer_complete(self, ip, file_name):
        self.computers[ip]['file'] = file_name
        self.progress_bars[ip].setVisible(False)
        
        info_label = self.pillar_widgets[ip].findChild(QLabel, f"info_{ip}")
        if info_label:
            short_name = file_name[:20] + "..." if len(file_name) > 20 else file_name
            info_label.setText(f"📄 Файл: {short_name}")
            info_label.setStyleSheet("""
                color: #27ae60; 
                font-weight: bold;
                padding: 5px;
                background: #f8f9fa;
                border: 1px solid #27ae60;
                border-radius: 3px;
            """)
        
        self.status_bar.setText(f"✅ Видеофайл загружен на {ip}")

    def on_transfer_error(self, ip, error_msg):
        self.progress_bars[ip].setVisible(False)
        self.status_bar.setText(f"❌ Ошибка загрузки на {ip}: {error_msg}")

    def on_transfer_finished(self, ip):
        if ip in self.active_transfers:
            del self.active_transfers[ip]

    def on_media_control_complete(self, ip, response):
        if response == "PLAYING":
            self.computers[ip]['running'] = True
            self.update_pillar_status(ip, 'playing')
            self.status_bar.setText(f"▶️ Видео запущено на {ip}")
        elif response == "STOPPED":
            self.computers[ip]['running'] = False
            self.update_pillar_status(ip, 'online')
            self.status_bar.setText(f"⏹️ Видео остановлено на {ip}")

    def on_media_control_error(self, ip, error_msg):
        self.status_bar.setText(f"❌ Ошибка на {ip}: {error_msg}")

    def on_power_control_complete(self, ip, response):
        if response.startswith("SHUTDOWN_SCHEDULED"):
            self.status_bar.setText(f"⏻ Выключение {ip} запланировано")
        elif response.startswith("REBOOT_SCHEDULED"):
            self.status_bar.setText(f"↻ Перезагрузка {ip} запланирована")
        elif response == "SHUTDOWN_CANCELLED":
            self.status_bar.setText(f"❌ Выключение {ip} отменено")
        else:
            self.status_bar.setText(f"⚡ {ip}: {response}")

    def on_power_control_error(self, ip, error_msg):
        self.status_bar.setText(f"❌ Ошибка управления питанием на {ip}: {error_msg}")

    def on_media_thread_finished(self, thread):
        if thread in self.media_threads:
            self.media_threads.remove(thread)

    def on_power_thread_finished(self, thread):
        if thread in self.power_threads:
            self.power_threads.remove(thread)

    def on_status_checker_finished(self):
        self.status_checker = None

    def closeEvent(self, event):
        if hasattr(self, 'status_checker') and self.status_checker:
            self.status_checker.stop()
            self.status_checker.wait(2000)
        
        for ip, thread in self.active_transfers.items():
            if thread.isRunning():
                thread.stop()
                thread.wait(1000)
        
        for thread in self.media_threads:
            if thread.isRunning():
                thread.stop()
                thread.wait(1000)
        
        for thread in self.power_threads:
            if thread.isRunning():
                thread.stop()
                thread.wait(1000)
        
        event.accept()

if __name__ == "__main__":
    app = QApplication([])
    app.setStyle("Fusion")
    
    font = QFont('Arial', 10)
    app.setFont(font)
    
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(255, 255, 255))
    palette.setColor(QPalette.WindowText, QColor(0, 0, 0))
    palette.setColor(QPalette.Base, QColor(255, 255, 255))
    palette.setColor(QPalette.AlternateBase, QColor(245, 245, 245))
    palette.setColor(QPalette.ToolTipBase, QColor(255, 255, 255))
    palette.setColor(QPalette.ToolTipText, QColor(0, 0, 0))
    palette.setColor(QPalette.Text, QColor(0, 0, 0))
    palette.setColor(QPalette.Button, QColor(240, 240, 240))
    palette.setColor(QPalette.ButtonText, QColor(0, 0, 0))
    palette.setColor(QPalette.BrightText, QColor(255, 255, 255))
    palette.setColor(QPalette.Highlight, QColor(52, 152, 219))
    palette.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
    app.setPalette(palette)
    
    window = ComputerControlApp()
    window.show()
    app.exec_()