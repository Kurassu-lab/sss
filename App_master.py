import tkinter as tk
import subprocess
import time
import sys
from tkinter import messagebox

class MasterController:
    def __init__(self, root):
        self.root = root
        self.root.title("Master Controller")
        self.root.geometry("350x200")
        self.root.configure(bg="#222222")
        
        # สถานะการทำงานของระบบรวม
        self.system_running = False
        self.node11_proc = None
        self.node22_proc = None
        
        # ข้อความแสดงสถานะ
        self.status_label = tk.Label(root, text="สถานะ: ระบบปิดอยู่ (Standby)", 
                                     font=("Helvetica", 12, "bold"), bg="#222222", fg="#FFA500")
        self.status_label.pack(pady=20)
        
        # ปุ่มควบคุมหลักปุ่มเดียว (START / STOP)
        self.btn_control = tk.Button(root, text="เริ่มทำงานทั้งหมด (START)", 
                                      font=("Helvetica", 14, "bold"), bg="#33CC33", fg="white",
                                      width=25, height=2, command=self.toggle_system, bd=0, cursor="hand2")
        self.btn_control.pack(pady=10)
        
        # เริ่มต้นลูปตรวจจับสถานะของ Node ย่อยในเบื้องหลัง (ทุกๆ 500 มิลลิวินาที)
        self.root.after(500, self.monitor_processes)

    def toggle_system(self):
        if not self.system_running:
            self.start_system()
        else:
            self.stop_system()

    def start_system(self):
        print("🚀 กำลังเปิดระบบคัดแยกสี...")
        self.system_running = True
        self.btn_control.config(text="หยุดทำงานทั้งหมด (STOP)", bg="#FF3333")
        self.status_label.config(text="สถานะ: ระบบกำลังทำงาน...", fg="#33CC33")
        
        # 1. รัน node22.py (แขนกล) ก่อนเพื่อให้บอร์ด Arduino บูตระบบกระแสไฟ
        self.node22_proc = subprocess.Popen([sys.executable, "node22.py"])
        time.sleep(1.5) # หน่วงเวลาเล็กน้อยลดการแย่งทรัพยากรคอมพิวเตอร์
        
        # 2. รัน node11.py (กล้อง YOLO) เปิดหน้าต่างสตรีมภาพ
        self.node11_proc = subprocess.Popen([sys.executable, "node11.py"])

    def stop_system(self):
        print("🛑 กำลังปิดระบบ...")
        self.system_running = False
        self.btn_control.config(text="เริ่มทำงานทั้งหมด (START)", bg="#33CC33")
        self.status_label.config(text="สถานะ: ระบบปิดอยู่ (Standby)", fg="#FFA500")
        
        # สั่งปิดโปรแกรมย่อยทั้งคู่แบบสะอาด
        if self.node11_proc and self.node11_proc.poll() is None:
            self.node11_proc.terminate()
        if self.node22_proc and self.node22_proc.poll() is None:
            self.node22_proc.terminate()
            
        self.node11_proc = None
        self.node22_proc = None

    def monitor_processes(self):
        """ 🛠️ ลอจิกพิเศษ: คอยเช็กว่าหุ่นยนต์ปิดตัวเองเพราะครบ 10 วินาทีแล้วหรือยัง """
        if self.system_running:
            # ถ้า node22.py (แขนกล) ดับเครื่องตัวเองเพราะไม่เจอของครบ 10 วิ (poll จะไม่เป็น None)
            if self.node22_proc and self.node22_proc.poll() is not None:
                print("⏳ ตรวจพบ: แขนกลหยุดทำงานอัตโนมัติ (Timeout 10s)")
                # สั่งรีเซ็ตปิดระบบกล้องตามทันที ปุ่มกดบนหน้าจอจะสลับกลับมาเป็น START อัตโนมัติ
                self.stop_system()
                self.status_label.config(text="สถานะ: ระบบปิดตัวอัตโนมัติ (Timeout 10s)", fg="#FF3333")
                messagebox.showinfo("แจ้งเตือนระบบ", "ระบบปิดการทำงานอัตโนมัติ เนื่องจากไม่พบวัตถุครบ 10 วินาที")
                
        # วนลูปเช็กซ้ำทุกๆ 0.5 วินาที
        self.root.after(500, self.monitor_processes)

    def on_closing(self):
        self.stop_system()
        self.root.destroy()

# ══════════════════════════════════════════════════════════════════════════════
#  รันโปรแกรมหน้าต่างควบคุมหลัก
# ══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    root = tk.Tk()
    app = MasterController(root)
    root.protocol("WM_DELETE_WINDOW", app.on_closing)
    root.mainloop()