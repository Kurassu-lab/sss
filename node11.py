import cv2
import zmq
import json
import time
from ultralytics import YOLO

# --- ตั้งค่า ZMQ Publisher ---
zmq_ctx = zmq.Context()
publisher = zmq_ctx.socket(zmq.PUB)
publisher.bind("tcp://0.0.0.0:5555") #[cite: 4]
ZMQ_TOPIC = "box_detect"

# --- โหลดโมเดล YOLO ---
model = YOLO("best.pt") #[cite: 2, 4]
cap = cv2.VideoCapture(0) #[cite: 2, 4]

print("📷 Vision Node พร้อมทำงาน ส่งข้อมูลผ่าน ZMQ...")

while True:
    ret, frame = cap.read()
    if not ret: 
        continue

    # ทำนายผลจากโมเดล YOLO โดยไม่พิมพ์ข้อความ Log ซ้ำซ้อน
    results = model(frame, verbose=False)[0]
    
    detected_color = "none"
    best_conf = 0.0
    best_cx = -1  # พิกัดเริ่มต้นแกน X เมื่อไม่พบกล่องสีใดๆ

    # วนลูปตรวจสอบกล่องที่ตรวจจับได้ทั้งหมดเพื่อหาตัวที่ความมั่นใจสูงสุด
    for box in results.boxes:
        conf = float(box.conf)
        
        # กรองค่าความมั่นใจขั้นต่ำ 0.5 และเลือกกล่องที่ชัดเจนที่สุด
        if conf >= 0.5 and conf > best_conf:
            best_conf = conf
            cls_id = int(box.cls)
            detected_color = model.names[cls_id]  # จะได้ชื่อคลาส เช่น "red", "green", "blue", "yellow"
            
            # คำนวณตำแหน่งกึ่งกลางกล่องแนวแกน X (Center-X)
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            best_cx = (x1 + x2) // 2
            
            # วาด Bounding Box สีเขียวรอบตัวกล่อง
            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
            
            # วาดจุดวงกลมสีแดงตรงจุดกึ่งกลางของวัตถุพอดี
            cv2.circle(frame, (best_cx, (y1 + y2) // 2), 6, (0, 0, 255), -1)
            
            # แสดงป้ายชื่อสี, ค่า cx และความเชื่อมั่นบนภาพ
            text = f"{detected_color} cx={best_cx}px ({conf:.2f})"
            cv2.putText(frame, text, (x1, y1 - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

    # แพ็คข้อมูล "สีที่เจอ" และ "พิกัดแกน X" ส่งผ่าน ZMQ ในรูปแบบ JSON ไปยัง node22.py
    payload = json.dumps({"color": detected_color, "cx": best_cx})
    publisher.send_string(f"{ZMQ_TOPIC} {payload}")

    # แสดงผลภาพสตรีมสดจากกล้อง
    cv2.imshow("Node 11 - YOLO Vision Tracking", frame)

    # กดปุ่ม 'q' บนคีย์บอร์ดเพื่อปิดการทำงานและออกจากลูป
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

# คืน Resource ของระบบกล้องและปิดหน้าต่างทั้งหมดให้ปลอดภัยเมื่อโปรแกรมจบทำงาน
cap.release()
cv2.destroyAllWindows()