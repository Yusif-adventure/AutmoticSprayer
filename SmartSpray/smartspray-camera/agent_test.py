import json
from smartspray_camera import check_room, start_camera, stop_camera

def handle_change(status):
    if status["room_confirmed_empty"]:
        print("\n>>> ALERT: room is empty, spraying could start")
    else:
        print("\n>>> ALERT: STOP SPRAYING!", status["message"])

start_camera(on_change=handle_change)
print("Press Enter to check the room, or type q to quit.")

while input() != "q":
    result = check_room()
    print(json.dumps(result, indent=2))
    print("DECISION:", "can spray" if result["room_confirmed_empty"] else "do NOT spray")

stop_camera()