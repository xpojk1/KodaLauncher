import subprocess
import sys
import os

os.chdir(r'C:\Users\PC\KodaLauncher')

# Run test_block4_simple.py
print("=" * 60)
print("RUNNING test_block4_simple.py")
print("=" * 60)
result = subprocess.run([sys.executable, 'test_block4_simple.py'], capture_output=True, text=True, timeout=60)
output = result.stdout
if result.stderr:
    output += '\nSTDERR: ' + result.stderr
print(output[-3000:] if len(output) > 3000 else output)
print("Return code:", result.returncode)

# Run test_block4_offline.py
print("\n\n" + "=" * 60)
print("RUNNING test_block4_offline.py")
print("=" * 60)
os.chdir(r'C:\Users\PC\KodaLauncher')
result = subprocess.run([sys.executable, 'test_block4_offline.py'], capture_output=True, text=True, timeout=120)
output = result.stdout
if result.stderr:
    output += '\nSTDERR: ' + result.stderr
print(output[-3000:] if len(output) > 3000 else output)
print("Return code:", result.returncode)

# Run test_block4_comprehensive.py
print("\n\n" + "=" * 60)
print("RUNNING test_block4_comprehensive.py")
print("=" * 60)
os.chdir(r'C:\Users\PC\KodaLauncher')
result = subprocess.run([sys.executable, 'test_block4_comprehensive.py'], capture_output=True, text=True, timeout=120)
output = result.stdout
if result.stderr:
    output += '\nSTDERR: ' + result.stderr
print(output[-3000:] if len(output) > 3000 else output)
print("Return code:", result.returncode)