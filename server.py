import socket
import threading
import os
import subprocess
import sys
import time
import platform
import ctypes
import win32api
import win32con

class FileServer:
    def __init__(self, host='0.0.0.0', port=5000):
        self.host = host
        self.port = port
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.running = True
        self.desktop_path = os.path.join(os.path.expanduser('~'), 'Desktop')
        self.last_received_file = None
        self.current_process = None
        # Разрешаем всю подсеть 10.119.135.x
        self.allowed_network = "10.119.135."
        # Разрешенные расширения видеофайлов
        self.allowed_extensions = {'.mp4', '.avi', '.mov', '.mkv', '.wmv', '.flv', '.webm', '.m4v'}
        self.clients_lock = threading.Lock()
        self.active_clients = set()
        self.shutdown_delay = 5  # Задержка перед выключением в секундах

        # Создаем папку для медиафайлов если не существует
        self.media_folder = os.path.join(self.desktop_path, "MediaPylonFiles")
        os.makedirs(self.media_folder, exist_ok=True)
        print(f"📁 Медиа-папка: {self.media_folder}")
        print(f"✅ Разрешена подсеть: {self.allowed_network}*")
        print(f"🎬 Разрешены видеофайлы: {', '.join(self.allowed_extensions)}")
        print(f"⚡ Добавлены команды: SHUTDOWN, REBOOT, CANCEL_SHUTDOWN")

    def is_ip_allowed(self, ip_address):
        """Проверяет, принадлежит ли IP разрешенной подсети"""
        return ip_address.startswith(self.allowed_network)

    def is_video_file(self, filename):
        """Проверяет, является ли файл видеофайлом"""
        _, ext = os.path.splitext(filename.lower())
        return ext in self.allowed_extensions

    def start(self):
        try:
            self.server_socket.bind((self.host, self.port))
            self.server_socket.listen(10)
            self.server_socket.settimeout(1.0)
            print(f"🚀 Сервер запущен на {self.host}:{self.port}")
            print(f"💾 Файлы сохраняются в: {self.media_folder}")
            print(f"🖥️  ОС: {platform.system()} {platform.release()}")
            print("⏳ Ожидание подключений...")

            while self.running:
                try:
                    client_socket, addr = self.server_socket.accept()
                    client_ip = addr[0]
                    print(f"🔗 Подключен: {client_ip}:{addr[1]}")
                    
                    if not self.is_ip_allowed(client_ip):
                        print(f"⛔ Отклонен (неразрешенная подсеть): {client_ip}")
                        try:
                            client_socket.sendall(b"NETWORK_NOT_ALLOWED")
                            client_socket.close()
                        except:
                            pass
                        continue
                    
                    print(f"✅ Разрешена подсеть: {client_ip}")
                    with self.clients_lock:
                        self.active_clients.add(client_socket)
                        
                    client_thread = threading.Thread(
                        target=self.handle_client, 
                        args=(client_socket, addr), 
                        daemon=True
                    )
                    client_thread.start()
                    
                except socket.timeout:
                    continue
                except Exception as e:
                    if self.running:
                        print(f"❌ Ошибка: {e}")
                    break
        except Exception as e:
            print(f"❌ Ошибка запуска: {e}")
        finally:
            self.stop()

    def handle_client(self, client_socket, addr):
        try:
            client_socket.settimeout(5.0)
            # Отправляем подтверждение авторизации
            client_socket.sendall(b"AUTH_SUCCESS")
            
            while self.running:
                try:
                    data = client_socket.recv(1024)
                    if not data:
                        break
                    
                    command = data.decode('utf-8').strip()
                    if not command:
                        continue

                    print(f"📨 {addr[0]}: {command}")

                    if command.startswith("DOWNLOAD:"):
                        filename = command[9:]
                        if not self.is_video_file(filename):
                            print(f"❌ Отклонен невидеофайл: {filename}")
                            client_socket.sendall(b"NOT_A_VIDEO_FILE")
                            continue
                        self.receive_file(client_socket, filename)
                    elif command == "PLAY":
                        self.play_video(client_socket)
                    elif command == "STOP":
                        self.stop_video(client_socket)
                    elif command == "STATUS":
                        status = "PLAYING" if self.is_video_playing() else "STOPPED"
                        client_socket.sendall(status.encode('utf-8'))
                    elif command == "PING":
                        client_socket.sendall(b"PONG")
                    elif command == "LIST_VIDEOS":
                        self.list_video_files(client_socket)
                    elif command == "SHUTDOWN":
                        self.shutdown_computer(client_socket)
                    elif command == "REBOOT":
                        self.reboot_computer(client_socket)
                    elif command == "CANCEL_SHUTDOWN":
                        self.cancel_shutdown(client_socket)
                    elif command == "GET_SYSTEM_INFO":
                        self.send_system_info(client_socket)

                except socket.timeout:
                    continue
                except Exception as e:
                    print(f"❌ Ошибка от {addr[0]}: {e}")
                    break

        except Exception as e:
            print(f"❌ Клиент {addr[0]}: {e}")
        finally:
            with self.clients_lock:
                if client_socket in self.active_clients:
                    self.active_clients.remove(client_socket)
            client_socket.close()
            print(f"🔌 Отключен: {addr[0]}")

    def shutdown_computer(self, client_socket):
        """Выключение компьютера"""
        try:
            print(f"⏰ Выключение компьютера через {self.shutdown_delay} секунд...")
            
            if sys.platform == "win32":
                # Для Windows
                os.system(f"shutdown /s /t {self.shutdown_delay}")
                message = f"SHUTDOWN_SCHEDULED_{self.shutdown_delay}s"
            elif sys.platform == "darwin":
                # Для macOS
                os.system(f"sudo shutdown -h +{self.shutdown_delay // 60}")
                message = f"SHUTDOWN_SCHEDULED_{self.shutdown_delay // 60}min"
            else:
                # Для Linux
                os.system(f"sudo shutdown -h +{self.shutdown_delay // 60}")
                message = f"SHUTDOWN_SCHEDULED_{self.shutdown_delay // 60}min"
            
            print(f"✅ Выключение запланировано")
            client_socket.sendall(message.encode('utf-8'))
            
        except Exception as e:
            print(f"❌ Ошибка выключения: {e}")
            client_socket.sendall(b"SHUTDOWN_ERROR")

    def reboot_computer(self, client_socket):
        """Перезагрузка компьютера"""
        try:
            print(f"⏰ Перезагрузка компьютера через {self.shutdown_delay} секунд...")
            
            if sys.platform == "win32":
                # Для Windows
                os.system(f"shutdown /r /t {self.shutdown_delay}")
                message = f"REBOOT_SCHEDULED_{self.shutdown_delay}s"
            elif sys.platform == "darwin":
                # Для macOS
                os.system(f"sudo shutdown -r +{self.shutdown_delay // 60}")
                message = f"REBOOT_SCHEDULED_{self.shutdown_delay // 60}min"
            else:
                # Для Linux
                os.system(f"sudo shutdown -r +{self.shutdown_delay // 60}")
                message = f"REBOOT_SCHEDULED_{self.shutdown_delay // 60}min"
            
            print(f"✅ Перезагрузка запланирована")
            client_socket.sendall(message.encode('utf-8'))
            
        except Exception as e:
            print(f"❌ Ошибка перезагрузки: {e}")
            client_socket.sendall(b"REBOOT_ERROR")

    def cancel_shutdown(self, client_socket):
        """Отмена запланированного выключения/перезагрузки"""
        try:
            print("❌ Отмена запланированного выключения/перезагрузки...")
            
            if sys.platform == "win32":
                # Для Windows
                os.system("shutdown /a")
                message = "SHUTDOWN_CANCELLED"
            elif sys.platform == "darwin":
                # Для macOS
                os.system("sudo killall shutdown")
                message = "SHUTDOWN_CANCELLED"
            else:
                # Для Linux
                os.system("sudo shutdown -c")
                message = "SHUTDOWN_CANCELLED"
            
            print("✅ Выключение/перезагрузка отменена")
            client_socket.sendall(message.encode('utf-8'))
            
        except Exception as e:
            print(f"❌ Ошибка отмены выключения: {e}")
            client_socket.sendall(b"CANCEL_ERROR")

    def send_system_info(self, client_socket):
        """Отправка информации о системе"""
        try:
            info = {
                "os": platform.system(),
                "os_version": platform.version(),
                "hostname": platform.node(),
                "processor": platform.processor(),
                "architecture": platform.architecture()[0],
                "python_version": platform.python_version()
            }
            
            info_str = "\n".join([f"{k}: {v}" for k, v in info.items()])
            client_socket.sendall(f"SYSTEM_INFO:\n{info_str}".encode('utf-8'))
            
        except Exception as e:
            print(f"❌ Ошибка получения информации о системе: {e}")
            client_socket.sendall(b"SYSTEM_INFO_ERROR")

    def list_video_files(self, client_socket):
        """Отправляет список доступных видеофайлов"""
        try:
            videos = []
            # Ищем видеофайлы в медиа-папке
            for f in os.listdir(self.media_folder):
                if self.is_video_file(f):
                    filepath = os.path.join(self.media_folder, f)
                    size = os.path.getsize(filepath)
                    size_mb = size / (1024 * 1024)
                    videos.append(f"{f}|{size_mb:.1f}MB")
            
            # Ищем на рабочем столе
            for f in os.listdir(self.desktop_path):
                if self.is_video_file(f):
                    filepath = os.path.join(self.desktop_path, f)
                    size = os.path.getsize(filepath)
                    size_mb = size / (1024 * 1024)
                    videos.append(f"{f}|{size_mb:.1f}MB")
            
            if videos:
                response = "VIDEOS:" + ";".join(videos)
            else:
                response = "NO_VIDEOS"
            
            client_socket.sendall(response.encode('utf-8'))
            
        except Exception as e:
            print(f"❌ Ошибка получения списка видео: {e}")
            client_socket.sendall(b"LIST_ERROR")

    def receive_file(self, client_socket, filename):
        try:
            # Проверяем, является ли файл видеофайлом
            if not self.is_video_file(filename):
                print(f"❌ Отклонен невидеофайл: {filename}")
                client_socket.sendall(b"NOT_A_VIDEO_FILE")
                return
                
            # Сохраняем файл в специальную папку
            filepath = os.path.join(self.media_folder, filename)
            client_socket.sendall(b"READY")
            print(f"📥 Получение видеофайла: {filename}")
            
            with open(filepath, 'wb') as f:
                total_received = 0
                
                while True:
                    data = client_socket.recv(65536)
                    if not data:
                        break
                    
                    if data.endswith(b"TRANSFER_COMPLETE"):
                        f.write(data[:-len(b"TRANSFER_COMPLETE")])
                        break
                    
                    f.write(data)
                    total_received += len(data)
            
            self.last_received_file = filepath
            file_size_mb = total_received / (1024 * 1024)
            print(f"✅ Получен видеофайл: {filename} ({file_size_mb:.1f} MB)")
            client_socket.sendall(b"TRANSFER_COMPLETE")

        except Exception as e:
            print(f"❌ Ошибка получения: {e}")
            try:
                client_socket.sendall(b"TRANSFER_ERROR")
            except:
                pass

    def play_video(self, client_socket):
        try:
            # Сначала останавливаем текущее видео
            self.stop_video_process()
            
            file_to_play = None
            
            # Используем последний полученный файл
            if self.last_received_file and os.path.exists(self.last_received_file):
                file_to_play = self.last_received_file
                print(f"🎯 Используем последний файл: {file_to_play}")
            else:
                # Ищем видеофайлы в медиа-папке
                video_files = [f for f in os.listdir(self.media_folder) 
                             if self.is_video_file(f)]
                if video_files:
                    latest_video = max(video_files, key=lambda f: os.path.getmtime(os.path.join(self.media_folder, f)))
                    file_to_play = os.path.join(self.media_folder, latest_video)
                    self.last_received_file = file_to_play
                    print(f"🎯 Найден видеофайл в медиа-папке: {file_to_play}")
                else:
                    # Ищем на рабочем столе
                    video_files = [f for f in os.listdir(self.desktop_path) 
                                 if self.is_video_file(f)]
                    if video_files:
                        latest_video = max(video_files, key=lambda f: os.path.getmtime(os.path.join(self.desktop_path, f)))
                        file_to_play = os.path.join(self.desktop_path, latest_video)
                        self.last_received_file = file_to_play
                        print(f"🎯 Найден видеофайл на рабочем столе: {file_to_play}")
                    else:
                        print("❌ Видеофайлы не найдены")
                        client_socket.sendall(b"NO_VIDEO_FOUND")
                        return

            if not file_to_play or not os.path.exists(file_to_play):
                print(f"❌ Файл не существует: {file_to_play}")
                client_socket.sendall(b"NO_VIDEO_FOUND")
                return

            print(f"🎬 Попытка воспроизведения: {os.path.basename(file_to_play)}")
            print(f"📂 Полный путь: {file_to_play}")
            
            # Нормализуем путь для Windows
            file_to_play = os.path.normpath(file_to_play)
            
            # Запускаем видео в отдельном процессе
            if sys.platform == "win32":
                success = self.play_video_windows(file_to_play)
            elif sys.platform == "darwin":
                success = self.play_video_mac(file_to_play)
            else:
                success = self.play_video_linux(file_to_play)
            
            if success:
                client_socket.sendall(b"PLAYING")
                print(f"✅ Видео запущено: {os.path.basename(file_to_play)}")
            else:
                client_socket.sendall(b"PLAY_ERROR")
                print(f"❌ Не удалось запустить видео: {os.path.basename(file_to_play)}")

        except Exception as e:
            print(f"❌ Ошибка воспроизведения: {e}")
            try:
                client_socket.sendall(b"PLAY_ERROR")
            except:
                pass

    def play_video_windows(self, file_path):
        """Запуск видео на Windows"""
        methods = [
            self._play_windows_method1,  # os.startfile
            self._play_windows_method2,  # subprocess с start
            self._play_windows_method3,  # через wmplayer
            self._play_windows_method4,  # через VLC
        ]
        
        for i, method in enumerate(methods):
            try:
                print(f"🔄 Попытка метода {i+1} для Windows...")
                if method(file_path):
                    print(f"✅ Метод {i+1} успешен")
                    return True
            except Exception as e:
                print(f"❌ Метод {i+1} failed: {e}")
        
        return False

    def _play_windows_method1(self, file_path):
        """Метод 1: os.startfile (самый надежный для Windows)"""
        try:
            print(f"🔧 Method 1: os.startfile('{file_path}')")
            os.startfile(file_path)
            self.current_process = None  # os.startfile не возвращает процесс
            return True
        except Exception as e:
            print(f"❌ Method 1 failed: {e}")
            return False

    def _play_windows_method2(self, file_path):
        """Метод 2: subprocess с start"""
        try:
            print(f"🔧 Method 2: start command")
            self.current_process = subprocess.Popen(
                ['start', '', file_path], 
                shell=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            time.sleep(1)  # Даем время для запуска
            return True
        except Exception as e:
            print(f"❌ Method 2 failed: {e}")
            return False

    def _play_windows_method3(self, file_path):
        """Метод 3: через Windows Media Player"""
        try:
            print(f"🔧 Method 3: Windows Media Player")
            wmp_path = "wmplayer.exe"
            self.current_process = subprocess.Popen(
                [wmp_path, file_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            time.sleep(1)
            return True
        except Exception as e:
            print(f"❌ Method 3 failed: {e}")
            return False

    def _play_windows_method4(self, file_path):
        """Метод 4: через VLC"""
        try:
            vlc_path = self.find_vlc()
            if vlc_path:
                print(f"🔧 Method 4: VLC Player")
                self.current_process = subprocess.Popen(
                    [vlc_path, file_path, "--fullscreen", "--play-and-exit"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
                time.sleep(1)
                return True
            return False
        except Exception as e:
            print(f"❌ Method 4 failed: {e}")
            return False

    def play_video_mac(self, file_path):
        """Запуск видео на Mac"""
        try:
            self.current_process = subprocess.Popen(
                ["open", file_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            return True
        except Exception as e:
            print(f"❌ Mac playback failed: {e}")
            return False

    def play_video_linux(self, file_path):
        """Запуск видео на Linux"""
        try:
            self.current_process = subprocess.Popen(
                ["xdg-open", file_path],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            return True
        except Exception as e:
            print(f"❌ Linux playback failed: {e}")
            return False

    def find_vlc(self):
        """Пытается найти путь к VLC Player"""
        possible_paths = [
            r"C:\Program Files\VideoLAN\VLC\vlc.exe",
            r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
            os.path.expanduser(r"~\AppData\Local\VLC\vlc.exe")
        ]
        
        for path in possible_paths:
            if os.path.exists(path):
                print(f"🔍 Найден VLC: {path}")
                return path
        print("🔍 VLC не найден")
        return None

    def stop_video_process(self):
        """Останавливает текущий процесс воспроизведения видео"""
        try:
            if self.current_process:
                try:
                    self.current_process.terminate()
                    self.current_process.wait(timeout=2)
                    print("✅ Процесс видео остановлен")
                except:
                    try:
                        self.current_process.kill()
                        print("✅ Процесс видео принудительно остановлен")
                    except:
                        print("⚠️ Не удалось остановить процесс видео")
                finally:
                    self.current_process = None
            
            # Останавливаем процессы видеоплееров
            if sys.platform == "win32":
                processes = [
                    "vlc.exe", "wmplayer.exe", "msedge.exe", "chrome.exe", 
                    "firefox.exe", "Video.UI.exe", "movies.exe", "MSPVideo.exe",
                    "Microsoft.Photos.exe", "FilmAndTV.exe", "potplayer.exe",
                    "mpc-hc.exe", "winamp.exe", "itunes.exe"
                ]
                
                for process in processes:
                    try:
                        result = subprocess.run(
                            ["taskkill", "/f", "/im", process], 
                            capture_output=True, 
                            timeout=1,
                            text=True
                        )
                        if result.returncode == 0:
                            print(f"✅ Остановлен: {process}")
                    except Exception as e:
                        # Игнорируем ошибки если процесс не найден
                        pass
            else:
                try:
                    subprocess.run(["pkill", "vlc"], capture_output=True, timeout=1)
                    subprocess.run(["pkill", "ffplay"], capture_output=True, timeout=1)
                except:
                    pass
                    
        except Exception as e:
            print(f"⚠️ Ошибка остановки: {e}")

    def stop_video(self, client_socket):
        try:
            print("⏹️ Остановка воспроизведения...")
            self.stop_video_process()
            client_socket.sendall(b"STOPPED")
            print("✅ Воспроизведение остановлено")

        except Exception as e:
            print(f"❌ Ошибка остановки: {e}")
            try:
                client_socket.sendall(b"STOP_ERROR")
            except:
                pass

    def is_video_playing(self):
        return self.current_process and self.current_process.poll() is None

    def stop(self):
        print("🛑 Остановка сервера...")
        self.running = False
        
        with self.clients_lock:
            for client_socket in list(self.active_clients):
                try:
                    client_socket.close()
                except:
                    pass
            self.active_clients.clear()
        
        self.stop_video_process()
        
        try:
            self.server_socket.close()
        except:
            pass
        
        print("✅ Сервер остановлен")

if __name__ == "__main__":
    server = FileServer()
    try:
        server.start()
    except KeyboardInterrupt:
        print("\n🛑 Остановлен пользователем")
        server.stop()
    except Exception as e:
        print(f"💥 Критическая ошибка: {e}")
        server.stop()