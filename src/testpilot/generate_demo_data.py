from pathlib import Path
from openpyxl import Workbook
ROOT = Path(__file__).resolve().parents[2]
data = ROOT / "data"
data.mkdir(exist_ok=True)
flash_devices = ["THIN-01","THIN-02","THIN-03","THIN-04","LAPTOP-01"]
cases = []
for device in flash_devices:
    cases.append((f"FLASH-{device}", f"Flash target eLux image {device}", "Environment", "P0", 5, "ELUX-7.2702.0.iso", "", "flash", device))
functional = [
("ELUX-002","First boot configuration","Installation","P1",3,"","FLASH-THIN-01","functional",""),
("ELUX-003","Configure wired server network","Network","P0",3,"","ELUX-002","functional",""),
("ELUX-004","Verify system bar","System bar","P2",1,"","ELUX-003","functional",""),
("ELUX-005","Verify command panel","Command panel","P2",1,"","ELUX-003","functional",""),
("ELUX-006","Verify date and time","Date and time","P2",1,"","ELUX-003","functional",""),
("ELUX-007","Verify desktop language","Desktop configuration","P2",2,"","ELUX-003","functional",""),
("ELUX-008","Verify diagnostics","Diagnostics","P1",3,"","ELUX-003","functional",""),
("ELUX-009","Verify firmware information","Firmware","P1",4,"","ELUX-003","functional",""),
("ELUX-010","Verify keyboard layout","Keyboard","P2",2,"","ELUX-003","functional",""),
("ELUX-011","Verify mouse settings","Mouse","P2",1,"","ELUX-003","functional",""),
("ELUX-012","Verify network speed settings","Network","P1",3,"","ELUX-003","functional",""),
("ELUX-013","Verify USB peripheral","Peripherals","P1",3,"usb","ELUX-003","functional",""),
("ELUX-014","Verify power management","Power management","P2",2,"","ELUX-003","functional",""),
("ELUX-015","Verify security login","Security","P0",4,"","ELUX-003","functional",""),
("ELUX-016","Verify Citrix connection","Citrix/CWA","P0",4,"headset","ELUX-003","functional",""),
("ELUX-017","Verify RDP session","RDP","P0",4,"","ELUX-003","functional",""),
("ELUX-018","Verify browser policy","Browser","P1",2,"","ELUX-003","functional",""),
("ELUX-019","Verify audio in session","Volume/Audio","P1",3,"headset","ELUX-016","functional",""),
("ELUX-020","Verify Scout registration","Scout","P1",4,"","ELUX-003","functional","")]
cases.extend(functional)
w = Workbook(); s = w.active
s.append(["caswid","summary","steps","module","priority","precondition","expected_result","execution_version","execution_date","difficulty","required_resources","dependency_ids","network_type","installation_media","flash_required","environment_state","task_type","target_device"])
for cid,summary,module,priority,diff,resource,dep,task,target_device in cases:
    s.append([cid,summary,"Execute according to test procedure",module,priority,"Target device available","Expected behavior is met","7.2702.0-Alpha1","2026-12-18",diff,resource,dep,"wired_server","ELUX-7.2702.0.iso" if task=="flash" else "",task=="flash","","flash" if task=="flash" else "functional",target_device])
w.save(data/"elux_v02702_alpha1_cases.xlsx")
w = Workbook(); s = w.active
s.append(["tester_id","name","available_days","fixed_device"])
for row in [("A","实习生A","all","THIN-01"),("B","实习生B","all","THIN-02"),("C","实习生C","all","THIN-03"),("D","实习生D","all","THIN-04"),("E","实习生E","all","LAPTOP-01")]:
    s.append(row)
w.save(data/"elux_testers.xlsx")
w = Workbook(); s = w.active
s.append(["resource_id","name","quantity","shared","allocation_mode"])
s.append(["usb","U盘",2,True,"parallel"]); s.append(["headset","耳机",2,True,"parallel"]); s.append(["ELUX-7.2702.0.iso","eLux安装盘",1,True,"sequential"])
w.save(data/"elux_resources.xlsx")

