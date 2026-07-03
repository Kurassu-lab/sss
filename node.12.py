import cv2
import numpy as np
import zmq
import json

# --- ตั้งค่า ZMQ Publisher ---
zmq_ctx = zmq.Context()
publisher = zmq_ctx.socket(zmq.PUB)
publisher.bind("tcp://0.0.0.0:5555")
ZMQ_TOPIC = "box_detect"

# --- 📌 1. กำหนดช่วงค่าสี HSV ของวัตถุหน้างานของคุณ ---
COLOR_RANGES = {
    "red":    {"lower": np.array([0, 153, 102]),    "upper": np.array([180, 255, 255])},
    "green":  {"lower": np.array([72, 153, 102]),   "upper": np.array([180, 255, 255])},
    "blue":   {"lower": np.array([93, 116, 72]),   "upper": np.array([180, 255, 255])},
    "yellow": {"lower": np.array([0, 55, 183]), "upper": np.array([180, 255, 255])}
}

cap = cv2.VideoCapture(0)
print("📸 ระบบวิเคราะห์ค่าสีแบบ Snapshot พร้อมทำงาน!")
print("⌨️ กดปุ่ม [ Spacebar ] เพื่อแคปภาพวิเคราะห์วัตถุทีละชิ้น...")

def process_snapshot(frame):
    """ ฟังก์ชันวิเคราะห์ภาพนิ่ง หาค่าสีและพิกัดพิกเซล cx """
    # แปลงภาพจาก BGR เป็น HSV
    hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
    
    detected_color = "none"
    best_cx = -1
    max_area = 0

    # วนลูปเช็กสีทุกสีที่ตั้งค่าไว้
    for color_name, limits in COLOR_RANGES.items():
        # สร้าง Mask กรองเอาเฉพาะสีนั้นๆ
        mask = cv2.inRange(hsv, limits["lower"], limits["upper"])
        
        # ค้นหาขอบเขต/กลุ่มก้อนของสี (Contours)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        
        for contour in contours:
            area = cv2.contourArea(contour)
            # กรองเอาวัตถุที่มีขนาดใหญ่พอ (ป้องกันสัญญาณรบกวน)
            if area > 500 and area > max_area:
                max_area = area
                detected_color = color_name
                
                # คำนวณหาจุดกึ่งกลางพิกเซล (Moments)
                M = cv2.moments(contour)
                if M["m00"] != 0:
                    best_cx = int(M["m10"] / M["m00"])
                    
                # วาดกรอบสี่เหลี่ยมรอบวัตถุบนภาพ Snapshot
                x, y, w, h = cv2.boundingRect(contour)
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 255, 0), 2)
                cv2.circle(frame, (best_cx, y + (h // 2)), 5, (0, 0, 255), -1)

    return detected_color, best_cx, frame

while True:
    ret, frame = cap.read()
    if not ret: continue

    cv2.imshow("Live Camera Stream", frame)
    key = cv2.waitKey(1) & 0xFF

    # 📸 เมื่อกดปุ่ม Spacebar จะทำตัวเป็น Snapshot แคปรูปเฟรมนั้นมาวิเคราะห์ทันที
    if key == ord(' '):
        print("\n📸 [Snapshot] กำลังวิเคราะห์รูปภาพ...")
        color, cx, processed_frame = process_snapshot(frame.copy())
        
        print(f"📊 ผลลัพธ์วิเคราะห์: สีที่เจอ = {color} | พิกัดกึ่งกลาง cx = {cx}px")
        
        # ส่งข้อมูลเข้าคิว ZMQ ไปให้แขนกลคีบเพียงครั้งเดียว
        payload = json.dumps({"color": color, "cx": cx})
        publisher.send_string(f"{ZMQ_TOPIC} {payload}")
        
        # แสดงผลภาพนิ่งที่โดนวิเคราะห์แล้วให้เห็น 1.5 วินาที
        cv2.imshow("Snapshot Result Analysis", processed_frame)
        cv2.waitKey(1500)
        cv2.destroyWindow("Snapshot Result Analysis")

    elif key == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()