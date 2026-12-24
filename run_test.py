import subprocess
import sys
result = subprocess.run([sys.executable, 'test_block4_real.py'], cwd='C:\\Users\\PC\\KodaLauncher', capture_output=True, text=True, timeout=60)
print('STDOUT:')
print(result.stdout)
print('STDERR:')
print(result.stderr)
print('Return code:', result.returncode)