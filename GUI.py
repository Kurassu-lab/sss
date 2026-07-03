import cv2
import json
import time
import pyfirmata2
import threading
import queue
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageTk
from ultralytics import YOLO

# ══════════════════════════════════════════════════════════════════════════════
#  📌 ส่วนตั้งค่าองศาและฮาร์ดแวร์ (ยกมาจากโค้ดเดิมของคุณ)
# ══════════════════════════════════════════════════════════════════════════════
COM_PORT     = "COM11"          #[cite: 2]

# 1. องศาที่คีบ (ออริจินัลของคุณ)
GRIPPER_OPEN  = 0   
GRIPPER_CLOSE = 160  

# 2. องศาตอน "หยิบกล่อง"
SHOULDER_DOWN = 20   
ELBOW_REACH   = 155  

# 3. องศาตอน "วางกล่อง"
DROP_SHOULDER = 20   
DROP_ELBOW    = 155  

# 4. ตัวปรับองศาเล็งกล้อง
CAMERA_FOV = 60  
BASE_ALIGN_OFFSET = 0  

# 5. องศาฐานสำหรับแยกโซนสี
ZONE_ANGLES = {
    "yellow": 0,  
    "green": 20,   
    "red": 165,    
    "blue": 180    
}

# ══════════════════════════════════════════════════════════════════════════════
#  🎯 ตัวแปร Global และการเชื่อมต่อระบบ
# ══════════════════════════════════════════════════════════════════════════════
target_queue = queue.Queue(maxsize=1)
system_active = False  # สวิตช์ควบคุมการทำงาน (True = เริ่ม, False = หยุด)
latest_frame_bgr = None # ตัวแปรเก็บเฟรมภาพล่าสุดสำหรับส่งไปแสดงบน GUI

print("🔌 กำลังเชื่อมต่อบอร์ด Arduino R3... (แนะนำให้เอามือช่วยประคองแขนกลไว้ 2 วินาทีแรก)")
board = pyfirmata2.Arduino(COM_PORT) #[cite: 2]
time.sleep(2.0)

gripper_servo  = board.get_pin('d:10:s')  #[cite: 2]
base_servo     = board.get_pin('d:11:s')  #[cite: 2]
shoulder_servo = board.get_pin('d:12:s')  #[cite: 2]
elbow_servo    = board.get_pin('d:13:s')  #[cite: 2]

def move_smooth(servo_obj, start_angle, end_angle, step=1, delay=0.03): #[cite: 2]
    direction = 1 if end_angle > start_angle else -1
    for angle in range(start_angle, end_angle + direction, step * direction):
        servo_obj.write(angle)
        time.sleep(delay)
    servo_obj.write(end_angle)

def set_home_pose(): #[cite: 2]
    gripper_servo.write(GRIPPER_OPEN) #[cite: 2]
    time.sleep(1) #[cite: 2]
    shoulder_servo.write(20) #[cite: 2]
    elbow_servo.write(70) #[cite: 2]
    time.sleep(1)
    base_servo.write(90) #[cite: 2]
    time.sleep(1) #[cite: 2]

# เซ็ตท่าเริ่มต้น
set_home_pose() #[cite: 2]

# ══════════════════════════════════════════════════════════════════════════════
#  🎥 THREAD 1: ระบบประมวลผลภาพ (YOLO)
# ══════════════════════════════════════════════════════════════════════════════
def vision_thread_func():
    global latest_frame_bgr
    print("📷 Vision Thread เริ่มทำงาน...")
    model = YOLO("best.pt") #[cite: 1]
    cap = cv2.VideoCapture(1) #[cite: 1]

    while True:
        ret, frame = cap.read() #[cite: 1]
        if not ret: continue #[cite: 1]

        results = model(frame, verbose=False)[0] #[cite: 1]
        detected_color = "none" #[cite: 1]
        best_conf = 0.0 #[cite: 1]
        best_cx = -1 #[cite: 1]

        for box in results.boxes: #[cite: 1]
            conf = float(box.conf) #[cite: 1]
            if conf >= 0.5 and conf > best_conf: #[cite: 1]
                best_conf = conf #[cite: 1]
                cls_id = int(box.cls) #[cite: 1]
                detected_color = model.names[cls_id] #[cite: 1]
                
                x1, y1, x2, y2 = map(int, box.xyxy[0]) #[cite: 1]
                best_cx = (x1 + x2) // 2 #[cite: 1]
                
                # วาดสัญลักษณ์
                cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2) #[cite: 1]
                cv2.circle(frame, (best_cx, (y1 + y2) // 2), 6, (0, 0, 255), -1) #[cite: 1]
                text = f"{detected_color} cx={best_cx}px ({conf:.2f})" #[cite: 1]
                cv2.putText(frame, text, (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2) #[cite: 1]

        # อัปเดตเฟรมภาพล่าสุดให้ GUI นำไปเรนเดอร์
        latest_frame_bgr = frame.copy()

        # ส่งพิกัดเข้า Queue เฉพาะตอนที่ระบบถูกกด "เริ่มทำงาน" เท่านั้น
        if system_active and detected_color != "none" and best_cx != -1:
            str_color = detected_color.lower()
            clean_color = next((k for k in ZONE_ANGLES.keys() if k in str_color), None)
            
            if clean_color is not None:
                if target_queue.full():
                    try: target_queue.get_nowait()
                    except queue.Empty: pass
                target_queue.put({"color": clean_color, "cx": best_cx})

        time.sleep(0.01)

    cap.release() #[cite: 1]

# ══════════════════════════════════════════════════════════════════════════════
#  🦾 THREAD 2: ระบบควบคุมแขนกล
# ══════════════════════════════════════════════════════════════════════════════
def arm_thread_func():
    print("🚀 Arm Control Thread พร้อมทำงาน!")
    current_base_angle = 90 #[cite: 2]

    while True:
        # ถ้าไม่ได้กดเริ่มทำงาน ให้ล้างคิวทิ้งและจอดรอ
        if not system_active:
            with target_queue.mutex:
                target_queue.queue.clear()
            time.sleep(0.1)
            continue

        try:
            task_data = target_queue.get(timeout=0.1)
        except queue.Empty:
            continue

        clean_color = task_data["color"]
        cx = task_data["cx"]

        print(f"\n🎯 แขนกลรับคำสั่งคีบ: '{clean_color}' ที่พิกัด x={cx}px")
        
        # สเตป 1: (ลอจิกคีบก่อนเล็งของคุณ)
        gripper_servo.write(GRIPPER_CLOSE) #[cite: 2]
        time.sleep(0.2) #[cite: 2]
        
        # สเตป 2: คำนวณเล็งฐาน (สูตรกึ่งกลาง 90 องศา)
        offset_pixels = 320 - cx  
        degree_per_pixel = CAMERA_FOV / 640.0  
        target_pick_angle = 90 + int(offset_pixels * degree_per_pixel) + BASE_ALIGN_OFFSET
        target_pick_angle = max(0, min(180, target_pick_angle))
        
        print(f"🔄 1. เล็งฐานไปที่องศา {target_pick_angle}°")
        move_smooth(base_servo, current_base_angle, target_pick_angle, step=2, delay=0.03) #[cite: 2]
        current_base_angle = target_pick_angle #[cite: 2]
        time.sleep(0.3) #[cite: 2]
        
        print("👇 2. ก้มแขนลงไปใกล้กล่อง...")
        move_smooth(shoulder_servo, 20, SHOULDER_DOWN, step=1, delay=0.03) #[cite: 2]
        move_smooth(elbow_servo, 70, ELBOW_REACH, step=2, delay=0.02) #[cite: 2]
        time.sleep(0.3) #[cite: 2]
        
        # ลอจิกคีบของคุณ
        print("💥 3. อยู่ใกล้กล่องแล้ว ทำการคีบ!")
        gripper_servo.write(GRIPPER_CLOSE) #[cite: 2]
        time.sleep(0.8) #[cite: 2]
        gripper_servo.write(GRIPPER_OPEN) #[cite: 2]
        time.sleep(0.8) #[cite: 2]
        
        print("🔼 4. ยกขึ้นพากล่องไปโซนสี...")
        move_smooth(elbow_servo, ELBOW_REACH, 70, step=2, delay=0.02) #[cite: 2]
        move_smooth(shoulder_servo, SHOULDER_DOWN, 20, step=1, delay=0.03) #[cite: 2]
        
        target_drop_angle = ZONE_ANGLES[clean_color] #[cite: 2]
        print(f"🚚 5. พากล่องไปที่หลุมสี '{clean_color}' (องศา {target_drop_angle}°)")
        move_smooth(base_servo, current_base_angle, target_drop_angle, step=2, delay=0.03) #[cite: 2]
        current_base_angle = target_drop_angle #[cite: 2]
        time.sleep(0.3) #[cite: 2]
        
        print("👇 6. ก้มลงไปที่หลุมวางสี...")
        move_smooth(shoulder_servo, 20, DROP_SHOULDER, step=1, delay=0.03) #[cite: 2]
        move_smooth(elbow_servo, 70, DROP_ELBOW, step=2, delay=0.02) #[cite: 2]
        time.sleep(0.4) #[cite: 2]
        
        # ลอจิกคีบตอนปล่อยของคุณ
        print("🎈 7. อ้าที่คีบปล่อยกล่อง!")
        gripper_servo.write(GRIPPER_CLOSE) #[cite: 2]
        time.sleep(0.8) #[cite: 2]
        
        print("🔄 8. ยกแขนกลับ สแตนด์บาย...")
        move_smooth(elbow_servo, DROP_ELBOW, 70, step=2, delay=0.02) #[cite: 2]
        move_smooth(shoulder_servo, DROP_SHOULDER, 20, step=1, delay=0.03) #[cite: 2]
        move_smooth(base_servo, current_base_angle, 90, step=2, delay=0.03) #[cite: 2]
        current_base_angle = 90 #[cite: 2]
        
        with target_queue.mutex:
            target_queue.queue.clear()
        time.sleep(1.5)
        print("✨ พร้อมรับชิ้นถัดไป!\n")

# ══════════════════════════════════════════════════════════════════════════════
#  🖥️ GUI INTERFACE (หน้าต่างหลักระบบ)
# ══════════════════════════════════════════════════════════════════════════════
root = tk.Tk()
root.title("YOLO Robotic Arm Sorting System")
root.geometry("700x600")
root.configure(bg="#222222")

# ส่วนแสดงภาพจากกล้อง
video_label = tk.Label(root, bg="black")
video_label.pack(pady=20, fill=tk.BOTH, expand=True)

# ฟังก์ชันสลับสถานะ ปุ่มเริ่ม / ปุ่มหยุด
def toggle_system():
    global system_active
    system_active = not system_active
    if system_active:
        btn_control.config(text="หยุดทำงาน (STOP)", bg="#FF3333", activebackground="#CC0000")
        status_label.config(text="สถานะ: ระบบกำลังทำงาน...", fg="#33CC33")
    else:
        btn_control.config(text="เริ่มทำงาน (START)", bg="#33CC33", activebackground="#009900")
        status_label.config(text="สถานะ: หยุดการทำงาน (Standby)", fg="#FFA500")
        # สั่งกลับท่าโฮมเมื่อกดหยุด
        threading.Thread(target=set_home_pose, daemon=True).start() #[cite: 2]

# แผงควบคุมด้านล่าง
status_label = tk.Label(root, text="สถานะ: หยุดการทำงาน (Standby)", font=("Helvetica", 12, "bold"), bg="#222222", fg="#FFA500")
status_label.pack(pady=5)

btn_control = tk.Button(root, text="เริ่มทำงาน (START)", font=("Helvetica", 14, "bold"), bg="#33CC33", fg="white",
                        width=25, height=2, command=toggle_system, bd=0, cursor="hand2")
btn_control.pack(pady=15)

# ฟังก์ชันดึงเฟรมจาก OpenCV มาอัปเดตบนหน้าต่าง GUI ทุกๆ 30 มิลลิวินาที
def update_gui_frame():
    global latest_frame_bgr
    if latest_frame_bgr is not None:
        frame_rgb = cv2.cvtColor(latest_frame_bgr, cv2.COLOR_BGR2RGB)
        img = Image.fromarray(frame_rgb)
        
        # ปรับขนาดภาพให้พอดีหน้าจอ GUI 
        img = img.resize((640, 400), Image.Resampling.LANCZOS)
        
        img_tk = ImageTk.PhotoImage(image=img)
        video_label.img_tk = img_tk  # ป้องกัน Garbage Collection ลบรูป
        video_label.config(image=img_tk)
        
    root.after(30, update_gui_frame)

# ฟังก์ชันตัดการทำงานเมื่อกดปิดหน้าต่างโปรแกรม
def on_closing():
    if messagebox.askokcancel("ออกจากโปรแกรม", "ต้องการปิดระบบคัดแยกสีใช่หรือไม่?"):
        global system_active
        system_active = False
        board.exit() #[cite: 2]
        root.destroy()

root.protocol("WM_DELETE_WINDOW", on_closing)

# ══════════════════════════════════════════════════════════════════════════════
#  🎬 เริ่มต้นการทำงานแบบคู่ขนาน (Multi-threading)
# ══════════════════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    t_vision = threading.Thread(target=vision_thread_func, daemon=True)
    t_arm    = threading.Thread(target=arm_thread_func, daemon=True)

    t_vision.start()
    t_arm.start()

    # เริ่มลูปอัปเดตเฟรมภาพบนหน้าจอ GUI
    root.after(30, update_gui_frame)
    root.mainloop()