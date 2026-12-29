import sys
sys.dont_write_bytecode = True

import os


# Add script directory to sys.path
scriptDir = os.path.dirname(__file__)
sys.path.append(scriptDir) if scriptDir not in sys.path else sys.path

if __name__ == "__main__":
    print("MAYA_NR")

