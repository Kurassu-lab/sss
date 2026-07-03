import json
import time
import zmq
import pyfirmata2

# ══════════════════════════════════════════════════════════════════════════════
#  📌 1. ตัวแปรองศาฐาน 5 จุด (🛠️ สามารถปรับเปลี่ยนมุมองศาจริงหน้างานได้ที่นี่)
# ══════════════════════════════════════════════════════════════════════════════
PICKUP_ANGLE_1 = 60   # สำหรับ วัตถุที่ 1 (พิกัด 587 px | ช่วงคือ 567 ถึง 607)
PICKUP_ANGLE_2 = 79   # สำหรับ วัตถุที่ 2 (พิกัด 467 px | ช่วงคือ 447 ถึง 487)
PICKUP_ANGLE_3 = 99   # สำหรับ วัตถุที่ 3 (พิกัด 328 px | ช่วงคือ 308 ถึง 348)
PICKUP_ANGLE_4 = 116  # สำหรับ วัตถุที่ 4 (พิกัด 180 px | ช่วงคือ 160 ถึง 200)
PICKUP_ANGLE_5 = 138  # สำหรับ วัตถุที่ 5 (พิกัด 37 px  | ช่วงคือ 17 ถึง 57) และเป็นจุด Standby

# ══════════════════════════════════════════════════════════════════════════════
#  📌 2. การตั้งค่าองศาแขนกลและกริปเปอร์ (ออริจินัลของคุณ)
# ══════════════════════════════════════════════════════════════════════════════
GRIPPER_OPEN  = 0   
GRIPPER_CLOSE = 100  

# ค่าองศาก้มไหล่และศอกที่คุณจะไปปรับแต่งหน้างานเอง
SHOULDER_DOWN = 68   
ELBOW_REACH   = 160  
DROP_SHOULDER = 3   
DROP_ELBOW    = 168

# โซนสีวางกล่องปลายทางของคุณ
ZONE_ANGLES = {
    "yellow": 0,  
    "green": 23,   
    "red": 168,    
    "blue": 180    
}

# ══════════════════════════════════════════════════════════════════════════════

COM_PORT     = "COM11"          #[cite: 2]
ZENDPOINT    = "tcp://localhost:5555" #[cite: 2]
ZTOPIC       = "box_detect"     #[cite: 2]

print("🔌 กำลังเชื่อมต่อบอร์ด... (แนะนำให้เอามือช่วยประคองแขนกลไว้ 2 วินาทีแรก)")
board = pyfirmata2.Arduino(COM_PORT) #[cite: 2]
time.sleep(2.0) 

gripper_servo  = board.get_pin('d:10:s')  #[cite: 2]
base_servo     = board.get_pin('d:11:s')  #[cite: 2]
shoulder_servo = board.get_pin('d:12:s')  #[cite: 2]
elbow_servo    = board.get_pin('d:13:s')  #[cite: 2]

zmq_ctx    = zmq.Context() #[cite: 2]
subscriber = zmq_ctx.socket(zmq.SUB) #[cite: 2]
subscriber.connect(ZENDPOINT) #[cite: 2]
subscriber.setsockopt_string(zmq.SUBSCRIBE, ZTOPIC) #[cite: 2]
subscriber.setsockopt(zmq.RCVTIMEO, 200) #[cite: 2]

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

# เริ่มต้นจัดท่าทาง
set_home_pose() #[cite: 2]
current_base_angle = 90 #[cite: 2]

print("🧹 ล้างคิวระบบภาพเก่า...")
time.sleep(1.0) #[cite: 2]
while True:
    try:
        subscriber.recv_string(zmq.DONTWAIT) #[cite: 2]
    except zmq.Again: #[cite: 2]
        break

print("🚀 ระบบล็อกพิกัด 5 จุดแบบใหม่ พร้อมคัดแยกวัตถุ!")

try:
    while True:
        latest_msg = None #[cite: 2]
        while True:
            try:
                latest_msg = subscriber.recv_string(zmq.DONTWAIT) #[cite: 2]
            except zmq.Again: #[cite: 2]
                break
        
        if latest_msg is None: #[cite: 2]
            time.sleep(0.05) #[cite: 2]
            continue

        try:
            topic, json_payload = latest_msg.split(" ", 1) #[cite: 2]
            data = json.loads(json_payload) #[cite: 2]
            raw_color = data["color"] #[cite: 2]
            cx = data["cx"] #[cite: 2]
        except Exception: #[cite: 2]
            continue

        # ══════════════════════════════════════════════════════════════════════
        #  🛠️ ลอจิกตรวจสอบช่วงพิกัดพิกเซลใหม่ (+- 20 พิกเซล)
        # ══════════════════════════════════════════════════════════════════════
        target_pick_angle = None

        if raw_color != "none" and cx != -1:
            # วัตถุที่ 1: ศูนย์กลาง 587 (ช่วง 567 ถึง 607 px)
            if 567 <= cx <= 607:
                target_pick_angle = PICKUP_ANGLE_1
                print(f"🎯 เจอวัตถุที่ 1 (px={cx}) -> หมุนฐานเล็งมุม {target_pick_angle}°")
            
            # วัตถุที่ 2: ศูนย์กลาง 467 (ช่วง 447 ถึง 487 px)
            elif 430 <= cx <= 487:
                target_pick_angle = PICKUP_ANGLE_2
                print(f"🎯 เจอวัตถุที่ 2 (px={cx}) -> หมุนฐานเล็งมุม {target_pick_angle}°")
            
            # วัตถุที่ 3: ศูนย์กลาง 328 (ช่วง 308 ถึง 348 px)
            elif 292 <= cx <= 348:
                target_pick_angle = PICKUP_ANGLE_3
                print(f"🎯 เจอวัตถุที่ 3 (px={cx}) -> หมุนฐานเล็งมุม {target_pick_angle}°")
            
            # วัตถุที่ 4: ศูนย์กลาง 180 (ช่วง 160 ถึง 200 px)
            elif 144 <= cx <= 205:
                target_pick_angle = PICKUP_ANGLE_4
                print(f"🎯 เจอวัตถุที่ 4 (px={cx}) -> หมุนฐานเล็งมุม {target_pick_angle}°")
                
            # วัตถุที่ 5: ศูนย์กลาง 37 (ช่วง 17 ถึง 57 px)
            elif 17 <= cx <= 60:
                target_pick_angle = PICKUP_ANGLE_5
                print(f"🎯 เจอวัตถุที่ 5 (px={cx}) -> หมุนฐานเล็งมุม {target_pick_angle}°")

        # ══════════════════════════════════════════════════════════════════════
        #  🦾 สเตปคีบทำงานปกติ (จะทำงานเมื่อพบวัตถุในระยะ 1 - 5 เท่านั้น)
        # ══════════════════════════════════════════════════════════════════════
        str_color = raw_color.lower() #[cite: 2]
        clean_color = None #[cite: 2]
        for color_key in ZONE_ANGLES.keys(): #[cite: 2]
            if color_key in str_color: #[cite: 2]
                clean_color = color_key #[cite: 2]
                break

        if clean_color is not None: #[cite: 2]
            print(f"🎬 เริ่มขั้นตอนคัดแยกกล่องสี: '{clean_color}'")
            
            # สเตป 1: ลอจิกของคุณ
            gripper_servo.write(GRIPPER_CLOSE) #[cite: 2]
            time.sleep(0.2) #[cite: 2]
            
            # สเตป 2: หมุนฐานไปยังพิกัด Slot ที่ตรวจจับเจอ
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
            time.sleep(0.8)  #[cite: 2]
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
            
            time.sleep(2.0) #[cite: 2]
            while True:
                try:
                    subscriber.recv_string(zmq.DONTWAIT) #[cite: 2]
                except zmq.Again: #[cite: 2]
                    break
            print("✨ พร้อมรับชิ้นถัดไป!\n")

except KeyboardInterrupt:
    print("\n🛑 หยุดการทำงาน")
finally:
    board.exit() #[cite: 2]
    subscriber.close() #[cite: 2]
    zmq_ctx.term() #[cite: 2]
    print("🏁 ปิดระบบเรียบร้อย")