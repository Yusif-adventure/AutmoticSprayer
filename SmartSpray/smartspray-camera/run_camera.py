"""Try the camera on its own:  python run_camera.py   (press q to quit)"""
import argparse
import json
import time

import cv2

from smartspray_camera import CameraConfig, check_room, start_camera, stop_camera


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default="0", help="webcam number or video file")
    parser.add_argument("--clear-after", type=float, default=10, help="seconds until 'empty'")
    parser.add_argument("--no-window", action="store_true", help="only print the JSON")
    args = parser.parse_args()

    source = int(args.source) if args.source.isdigit() else args.source
    monitor = start_camera(
        CameraConfig(source=source, clear_after_s=args.clear_after),
        on_change=lambda s: print(">>> CHANGED: confirmed empty =", s["room_confirmed_empty"]),
    )
    last_print = 0.0
    try:
        while True:
            status = check_room()
            if time.monotonic() - last_print >= 1:
                last_print = time.monotonic()
                print(json.dumps(status), flush=True)
            if args.no_window:
                time.sleep(0.1)
                continue
            frame, people = monitor.snapshot()
            if frame is not None:
                for p in people:
                    x1, y1, x2, y2 = p.box
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 140, 255), 2)
                    cv2.putText(frame, f"{p.confidence:.0%}", (x1, max(y1 - 6, 14)),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 140, 255), 2)
                colour = (0, 170, 0) if status["room_confirmed_empty"] else (0, 0, 220)
                cv2.rectangle(frame, (0, 0), (frame.shape[1], 30), colour, -1)
                cv2.putText(frame, status["message"], (8, 21),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
                cv2.imshow("SmartSpray camera", frame)
            if cv2.waitKey(50) & 0xFF == ord("q"):
                break
    except KeyboardInterrupt:
        pass
    finally:
        stop_camera()
        if not args.no_window:
            cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
