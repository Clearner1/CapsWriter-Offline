# coding: utf-8
import sys
import os
import socket
import threading
import subprocess
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, scrolledtext
from tkinter import ttk

def get_base_dir():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent
    else:
        return Path(__file__).parent

def get_python_exe():
    """获取 venv 中的 Python 解释器路径（兼容 EXE 和 .py 两种运行模式）"""
    if getattr(sys, 'frozen', False):
        # 编译为 EXE 后，sys.executable 是 EXE 自身，需要找到 venv 里的 Python
        venv_python = Path(sys.executable).parent / "venv" / "Scripts" / "python.exe"
        if venv_python.exists():
            return str(venv_python)
        # 如果 venv 不存在，回退到系统 Python
        return "python"
    else:
        return sys.executable

BASE_DIR = get_base_dir()
PYTHON_EXE = get_python_exe()

class TranscriberGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("CapsWriter-Offline 视频转录助手")
        self.root.geometry("800x550")
        self.root.minsize(650, 450)
        
        # 初始化进程状态
        self.server_process = None
        self.current_process = None
        
        # 拦截关闭窗口事件
        self.root.protocol("WM_DELETE_WINDOW", self.on_closing)
        
        # 设置界面风格
        self.style = ttk.Style()
        self.style.theme_use('vista') # 采用系统原生风格
        
        self.create_widgets()
        self.check_server()

    def create_widgets(self):
        # 1. 服务端状态区域
        status_frame = ttk.LabelFrame(self.root, text=" 服务端状态检测 ", padding=10)
        status_frame.pack(fill="x", padx=15, pady=10)
        
        self.status_label = ttk.Label(status_frame, text="检测中...", font=("Microsoft YaHei", 10, "bold"))
        self.status_label.pack(side="left", padx=5)
        
        btn_refresh = ttk.Button(status_frame, text="重新检测", command=self.check_server)
        btn_refresh.pack(side="right", padx=5)
        
        self.btn_stop_server = ttk.Button(status_frame, text="停止服务端", command=self.stop_server_process)
        self.btn_stop_server.pack(side="right", padx=5)
        self.btn_stop_server.pack_forget()  # 初始隐藏
        
        self.btn_start_server = ttk.Button(status_frame, text="启动服务端", command=self.start_server_process)
        self.btn_start_server.pack(side="right", padx=5)

        # 2. 视频输入与控制区域
        input_frame = ttk.LabelFrame(self.root, text=" 转录任务配置 ", padding=10)
        input_frame.pack(fill="x", padx=15, pady=5)
        
        ttk.Label(input_frame, text="视频链接 (支持 B站、YouTube等):", font=("Microsoft YaHei", 9)).pack(anchor="w", pady=2)
        
        self.url_var = tk.StringVar()
        self.url_entry = ttk.Entry(input_frame, textvariable=self.url_var, font=("Segoe UI", 10))
        self.url_entry.pack(fill="x", pady=5)
        self.url_entry.focus()
        
        # 控制按钮
        action_frame = ttk.Frame(input_frame)
        action_frame.pack(fill="x", pady=5)
        
        self.btn_start = ttk.Button(action_frame, text="开始下载并转录", command=self.start_process_thread)
        self.btn_start.pack(side="right", padx=5)
        
        self.btn_clear = ttk.Button(action_frame, text="清空输入", command=lambda: self.url_var.set(""))
        self.btn_clear.pack(side="right", padx=5)

        # 3. 极客风格日志控制台
        log_frame = ttk.LabelFrame(self.root, text=" 实时执行日志 (支持进度原地刷新) ", padding=10)
        log_frame.pack(fill="both", expand=True, padx=15, pady=10)
        
        # 采用深色背景展现终端极客风格
        self.log_area = scrolledtext.ScrolledText(
            log_frame, wrap=tk.WORD, 
            font=("Consolas", 10), 
            bg="#1e1e1e", fg="#d4d4d4",
            insertbackground="white" # 光标颜色
        )
        self.log_area.pack(fill="both", expand=True)
        self.log_area.config(state="disabled") # 初始只读
        
    def _is_server_process_alive(self):
        """检查由 GUI 拉起的服务端进程是否仍然存活"""
        if self.server_process is None:
            return False
        return self.server_process.poll() is None

    def check_server(self):
        """测试 6016 端口是否开放，以判断服务端是否启动"""
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.8)
            s.connect(('127.0.0.1', 6016))
            s.close()
            self.status_label.config(text="🟢 服务端连接正常 (端口: 6016)", foreground="#2e7d32")
            self.btn_start.config(state="normal")
            # 服务端在线：隐藏启动按钮，显示停止按钮（仅当是 GUI 自己启动的）
            self.btn_start_server.pack_forget()
            if self._is_server_process_alive():
                self.btn_stop_server.pack(side="right", padx=5)
            else:
                self.btn_stop_server.pack_forget()
            return True
        except Exception:
            self.status_label.config(text="🔴 服务端未启动 (请启动或点击右侧按钮)", foreground="#c62828")
            self.btn_start.config(state="disabled")
            # 服务端离线：隐藏停止按钮，显示启动按钮并确保可点击
            self.btn_stop_server.pack_forget()
            self.btn_start_server.config(state="normal")
            self.btn_start_server.pack(side="right", padx=5)
            return False

    def start_server_process(self):
        """在后台异步拉起服务端 start_server.py 进程"""
        self.btn_start_server.config(state="disabled")
        
        python_exe = PYTHON_EXE
        server_script = BASE_DIR / "start_server.py"
        
        creationflags = 0
        if sys.platform == "win32":
            # Windows 下不弹出黑窗，自动后台运行并最小化到托盘
            creationflags = subprocess.CREATE_NO_WINDOW
            
        try:
            self.server_process = subprocess.Popen(
                [python_exe, str(server_script)],
                creationflags=creationflags,
                close_fds=True
            )
            
            # 清空控制台并打印日志
            self.log_area.config(state="normal")
            self.log_area.delete("1.0", tk.END)
            self.log_area.config(state="disabled")
            
            self.log_normal("[*] 正在后台拉起服务端进程...\n")
            self.log_normal("[*] Qwen-ASR 模型加载可能需要 5-10 秒，正在自动检测就绪状态...\n")
            
            # 开启循环检测，最多尝试 25 次 (25 秒)
            self.check_server_loop(attempts=25)
        except Exception as e:
            messagebox.showerror("错误", f"后台启动服务端失败: {e}")
            self.btn_start_server.config(state="normal")

    def check_server_loop(self, attempts):
        """轮询检测服务端端口是否就绪"""
        if self.check_server():
            self.log_normal("\n[*] 服务端已成功启动并加载模型！转录功能已就绪。\n")
        elif attempts > 0:
            self.log_normal(".")
            self.root.after(1000, lambda: self.check_server_loop(attempts - 1))
        else:
            self.log_normal("\n[!] 检测超时，服务端加载可能遇到问题，请手动运行 start_server.py 查看错误。\n")
            self.btn_stop_server.pack_forget()
            self.btn_start_server.pack(side="right", padx=5)

    def stop_server_process(self):
        """停止由 GUI 拉起的服务端进程"""
        if not self._is_server_process_alive():
            self.server_process = None
            self.check_server()
            return
        
        self.log_normal("\n[*] 正在停止服务端进程...\n")
        self._kill_server()
        self.log_normal("[*] 服务端已停止。\n")
        self.check_server()

    def log_normal(self, message):
        """在控制台末尾追加普通文本并自动换行"""
        self.log_area.config(state="normal")
        self.log_area.insert(tk.END, message)
        self.log_area.see(tk.END)
        self.log_area.config(state="disabled")

    def log_overwrite_last_line(self, message):
        """覆盖控制台的最后一行文本 (用于 \r 进度条更新)"""
        self.log_area.config(state="normal")
        # 找到最后一行字符的起始点
        last_line_index = self.log_area.index("end-1c linestart")
        self.log_area.delete(last_line_index, "end")
        self.log_area.insert("end", message)
        self.log_area.see(tk.END)
        self.log_area.config(state="disabled")

    def start_process_thread(self):
        url = self.url_var.get().strip()
        if not url:
            messagebox.showwarning("警告", "请输入视频链接！")
            return
            
        if not self.check_server():
            messagebox.showerror("错误", "检测到服务端已断开，无法进行转录！")
            return
            
        # 禁用按钮，清空控制台
        self.btn_start.config(state="disabled")
        self.log_area.config(state="normal")
        self.log_area.delete("1.0", tk.END)
        self.log_area.config(state="disabled")
        
        self.log_normal("[*] 任务已提交，准备开始执行...\n")
        
        # 启动后台线程，避免阻塞 GUI
        t = threading.Thread(target=self.run_pipeline, args=(url,), daemon=True)
        t.start()

    def run_pipeline(self, url):
        download_dir = BASE_DIR / "download"
        download_dir.mkdir(parents=True, exist_ok=True)
        
        python_exe = PYTHON_EXE
        
        # 1. 运行 yt-dlp 下载
        self.log_normal("[*] 步骤 1/2: 正在下载视频...\n")
        dl_cmd = [
            python_exe, "-m", "yt_dlp",
            "-P", str(download_dir),
            "--merge-output-format", "mp4",
            url
        ]
        
        success = self.run_subprocess_with_progress(dl_cmd)
        if not success:
            self.log_normal("\n[!] 视频下载失败，任务中断！\n")
            self.root.after(0, lambda: self.btn_start.config(state="normal"))
            return
            
        # 查找最新下载的视频文件
        files = list(download_dir.glob("*"))
        # 过滤掉正在下载的临时文件 (比如 .part, .temp, .ytdl)
        valid_files = [f for f in files if f.suffix.lower() not in ['.part', '.ytdl', '.temp']]
        if not valid_files:
            self.log_normal("\n[!] 错误：未在下载文件夹中找到完成的视频文件。\n")
            self.root.after(0, lambda: self.btn_start.config(state="normal"))
            return
            
        latest_file = max(valid_files, key=os.path.getmtime)
        self.log_normal(f"\n\n[*] 步骤 2/2: 视频下载成功！开始进行语音转录...")
        self.log_normal(f"\n[*] 目标文件：{latest_file.name}\n\n")
        
        # 2. 运行 CapsWriter-Offline 客户端进行转录
        client_script = BASE_DIR / "start_client.py"
        transcribe_cmd = [
            python_exe, str(client_script), str(latest_file)
        ]
        
        success = self.run_subprocess_with_progress(transcribe_cmd)
        if success:
            self.log_normal(f"\n[*] 任务全部完成！")
            self.log_normal(f"\n[*] 结果文件已成功保存在视频同目录下：")
            self.log_normal(f"\n    - 纯文本：{latest_file.with_suffix('.txt').name}")
            self.log_normal(f"\n    - 字幕轴：{latest_file.with_suffix('.srt').name}\n")
        else:
            self.log_normal(f"\n[!] 转录客户端执行异常退出。\n")
            
        # 恢复开始按钮状态
        self.root.after(0, lambda: self.btn_start.config(state="normal"))

    def run_subprocess_with_progress(self, cmd):
        """流式读取子进程输出，精准处理 \r 以支持原地更新进度"""
        try:
            creationflags = 0
            if sys.platform == "win32":
                # 防止在后台弹窗黑命令行窗口
                creationflags = subprocess.CREATE_NO_WINDOW
                
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                bufsize=1,
                creationflags=creationflags
            )
            self.current_process = process
            
            buffer = ""
            while True:
                # 逐个字符读取，以便捕捉 \r 换行符
                char = process.stdout.read(1)
                if not char:
                    break
                    
                if char == '\r':
                    # 原地覆盖当前行
                    self.root.after(0, lambda text=buffer: self.log_overwrite_last_line(text))
                    buffer = ""
                elif char == '\n':
                    # 输出常规行
                    self.root.after(0, lambda text=buffer: self.log_normal(text + "\n"))
                    buffer = ""
                else:
                    buffer += char
            
            # 如果缓冲区还有残留数据
            if buffer:
                self.root.after(0, lambda text=buffer: self.log_normal(text))
                
            process.wait()
            self.current_process = None
            return process.returncode == 0
        except Exception as e:
            self.root.after(0, lambda: self.log_normal(f"[!] 启动子进程失败: {e}\n"))
            self.current_process = None
            return False

    def _kill_process_tree(self, proc):
        """使用 taskkill 强制杀死进程及其子进程树"""
        if proc is None:
            return
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
        except Exception:
            try:
                proc.terminate()
            except Exception:
                pass

    def _kill_server(self):
        """杀死服务端进程并清理状态"""
        self._kill_process_tree(self.server_process)
        self.server_process = None

    def on_closing(self):
        """当关闭 GUI 窗口时，处理子进程的生命周期"""
        # 1. 始终杀死正在进行的下载/转录任务
        self._kill_process_tree(self.current_process)
        
        # 2. 如果服务端是由 GUI 启动的且仍在运行，询问用户
        if self._is_server_process_alive():
            answer = messagebox.askyesnocancel(
                "关闭确认",
                "服务端仍在运行中。\n\n"
                "是否同时关闭服务端？\n\n"
                "• 是(Y)：关闭软件，同时停止服务端\n"
                "• 否(N)：关闭软件，服务端保持后台运行\n"
                "• 取消：不关闭软件"
            )
            if answer is None:  # 取消
                return
            if answer:  # 是
                self._kill_server()
            # answer == False (否)：不杀服务端，直接关闭 GUI
        
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = TranscriberGUI(root)
    root.mainloop()
