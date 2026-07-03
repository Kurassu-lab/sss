import json
import zmq
import pyfirmata2

# ────────────────────────────────────────────────────────────────
#  ตั้งค่าพอร์ต (เช็กจาก Device Manager ให้ตรงกับบอร์ดในรูปของคุณ)
# ────────────────────────────────────────────────────────────────
COM_PORT = "COM11" #[cite: 5, 11]
ZENDPOINT = "tcp://localhost:5555" #
ZTOPIC = "box_detect"

print("🔌 กำลังเชื่อมต่อบอร์ด Arduino R3...")
board = pyfirmata2.Arduino(COM_PORT) #[cite: 5, 11]

# ✅ ประกาศเหลือตัวเดียวตามที่คุณอยากลองครับ
gripper_servo = board.get_pin('d:10:s') #[cite: 5, 11]

# ตั้งค่าเซ็ตระบบรับข้อมูลจากกล้อง (ZMQ)
zmq_ctx = zmq.Context()
subscriber = zmq_ctx.socket(zmq.SUB)
subscriber.connect(ZENDPOINT)
subscriber.setsockopt_string(zmq.SUBSCRIBE, ZTOPIC) #[cite: 5, 8]
subscriber.setsockopt(zmq.RCVTIMEO, 1000) #

print("🚀 เริ่มต้นการทดสอบ: ขยับกล่องสีเขียวเพื่อให้ Servo D10 หมุนตาม...")

try:
    while True:
        try:
            raw_msg = subscriber.recv_string()
            topic, json_payload = raw_msg.split(" ", 1)
            data = json.loads(json_payload)
            
            cx = data["cx"]
            color = data["color"]
        except zmq.Again:
            continue #[cite: 5]

        # ถ้ากล้องตรวจเจอวัตถุ (ค่า cx ไม่เท่ากับ -1)
        if cx != -1: #[cite: 5]
            # 🔄 ลอจิกแปลงพิกัดหน้าจอ (0 ถึง 640) ให้กลายเป็นองศาเซอร์โว (0 ถึง 180) โดยตรง
            # กล่องอยู่ซ้ายสุด (cx = 0) -> เซอร์โวหมุนไป 0 องศา
            # กล่องอยู่ขวาสุด (cx = 640) -> เซอร์โวหมุนไป 180 องศา
            target_angle = int(cx * 180 / 640)
            
            print(f"📦 เจอสี: {color} | พิกัดหน้าจอ cx: {cx}px -> สั่ง Servo D10 หมุนไปที่: {target_angle}°")
            gripper_servo.write(target_angle)

except KeyboardInterrupt:
    print("\n🛑 หยุดการทำงานโดยผู้ใช้") #[cite: 11]
finally:
    board.exit() #[cite: 5, 11]
    subscriber.close() #[cite: 5]
    zmq_ctx.term() #[cite: 5]
    print("🏁 ปิดระบบทดสอบเรียบร้อย")