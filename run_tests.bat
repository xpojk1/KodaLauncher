@echo off
cd C:\Users\PC\KodaLauncher
python test_block4_simple.py > test_simple_out.txt 2>&1
echo ERRORLEVEL=%errorlevel% >> results.txt
type test_simple_out.txt >> results.txt
echo.
echo.
python test_block4_offline.py > test_offline_out.txt 2>&1
echo ERRORLEVEL=%errorlevel% >> results.txt
type test_offline_out.txt >> results.txt
echo.
echo.
python test_block4_comprehensive.py > test_comprehensive_out.txt 2>&1
echo ERRORLEVEL=%errorlevel% >> results.txt
type test_comprehensive_out.txt >> results.txt
echo.
echo.
echo ALL TESTS COMPLETE
type results.txt