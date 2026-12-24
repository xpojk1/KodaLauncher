import sys
import os

sys.path.insert(0, r'C:\Users\PC\KodaLauncher')

# Run test_block4_simple.py
print("=" * 60)
print("RUNNING test_block4_simple.py")
print("=" * 60)
os.system('python test_block4_simple.py')
print("\n\n")

# Run test_block4_offline.py
print("=" * 60)
print("RUNNING test_block4_offline.py")
print("=" * 60)
os.system('python test_block4_offline.py')
print("\n\n")

# Run test_block4_comprehensive.py
print("=" * 60)
print("RUNNING test_block4_comprehensive.py")
print("=" * 60)
os.system('python test_block4_comprehensive.py')
print("\n\n")

# For test_block4_real.py, we need to handle TEST 11 mock issue
print("=" * 60)
print("CHECKING test_block4_real.py structure")
print("=" * 60)
# Read the test file to understand TEST 11
with open('test_block4_real.py', 'r') as f:
    content = f.read()
    # Find TEST 11 section
    idx = content.find('TEST 11')
    if idx >= 0:
        print("TEST 11 found in test_block4_real.py")
        # Print lines around TEST 11
        lines = content[idx:idx+500]
        print(lines[:300])