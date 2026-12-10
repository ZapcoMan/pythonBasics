import os
import time

def show_banner():
    print("MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMM   Sucodesu")
    print("M       MMM M       MMM MMM     MMM MM       MM   Sucodesu")
    print("M  MMMM   M M  MMMM   M M   MMM   M M  MMMMM  M   Sucodesu")
    print("M  MMMMM  M M  MMMMM  M M  MMMMM  M M        MM   Sucodesu")
    print("M  MMMMM  M M  MMMMM  M M  MMMMM  M MMMMMMM   M   Sucodesu")
    print("M  MMMM   M M  MMMM   M M   MMM   M M   MMM   M   Sucodesu")
    print("M        MM M        MM MMM     MMM MM       MM   Sucodesu")
    print("MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMM   Sucodesu")
    print("===================== SEVERE WARNING =====================")
    print("You are crossing the legal and ethical boundary. ")
    print("Exit now, or wait 3s.")
    print("Authorized isolated lab environments only.")
    print("==========================================================")
    time.sleep(1)
    print("3"); time.sleep(1)
    print("2"); time.sleep(1)
    print("1"); time.sleep(1)
    print("Starting...")
    time.sleep(1)
    print("")

    ret = os.system("figlet DDOS-Attack 2>/dev/null" if os.name != 'nt' else "figlet DDOS-Attack 2>nul")
    if ret != 0:
        print(r" ____  ____   ___  ____          _   _   _             _     ")
        print(r"|  _ \|  _ \ / _ \/ ___|        / \ | |_| |_ __ _  ___| | __ ")
        print(r"| | | | | | | | | \___ \ _____ / _ \| __| __/ _` |/ __| |/ / ")
        print(r"| |_| | |_| | |_| |___) |_____/ ___ \ |_| || (_| | (__|   <  ")
        print(r"|____/|____/ \___/|____/     /_/   \_\__|\__\__,_|\___|_|\_\ ")
    print("==================================================================")
    print("Author  : Su-StackTrace")
    print("GitHub  : https://github.com/BC-809/DDoS-Attack_t3g85hxb670.git")
    print("==================================================================")
    print("")

if __name__ == "__main__":
    show_banner()
