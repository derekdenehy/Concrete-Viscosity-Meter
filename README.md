# Concrete Viscosity Meter

---

## Step 1 — Install Git

Git is a free tool that lets you download and update the program easily. You only need to do this once.

### Mac
1. Open **Terminal** — press **Cmd + Space**, type **Terminal**, press **Enter**
2. Type this and press Enter:
   ```
   git --version
   ```
3. If you see a version number, Git is already installed — **skip to Step 2**
4. If you see an error, a popup may appear asking you to install developer tools — click **Install** and wait for it to finish
5. If no popup appears, go to **git-scm.com/download/mac** and download the installer, open it and follow the prompts
6. Once installed, close Terminal and reopen it, then type `git --version` again to confirm it worked

### Windows
1. Go to **git-scm.com/download/win**
2. The download should start automatically — if not click the link on the page
3. Open the downloaded file and click through the installer using all the default settings — just keep clicking **Next** then **Install**
4. Once installed you will have a new program called **Git Bash** in your Start menu — you will use this instead of Command Prompt for the next step

---

## Step 2 — Download the Program

### Mac
1. In Terminal, copy and paste this line and press Enter:
   ```
   cd ~/Desktop && git clone https://github.com/YOURUSERNAME/concrete-viscosity-meter.git
   ```
2. A folder called **concrete-viscosity-meter** will appear on your Desktop

### Windows
1. Open **Git Bash** from the Start menu
2. Copy and paste this line and press Enter:
   ```
   cd ~/Desktop && git clone https://github.com/YOURUSERNAME/concrete-viscosity-meter.git
   ```
3. A folder called **concrete-viscosity-meter** will appear on your Desktop



---

## Step 3 — Install Python

### Mac
1. Open **Terminal** and run:
   ```
   brew install python
   ```
   If you get an error saying brew is not found, first install Homebrew by running:
   ```
   /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
   ```
   Then run `brew install python` again

2. Confirm it worked:
   ```
   python3 --version
   ```
   You should see a version number

### Windows
1. Open **Command Prompt** and run:
   ```
   winget install Python.Python.3
   ```
2. Close Command Prompt and reopen it, then confirm it worked:
   ```
   python --version
   ```
   You should see a version number

   > **If winget is not found:** Download Python manually from **python.org/downloads** — during installation make sure to check **"Add Python to PATH"**

---

## Step 4 — Install the LabJack Driver

The LabJack T7 device needs a driver to talk to your computer. This only needs to be done once.

1. Go to **labjack.com**
2. Navigate to: **Support → Software & Driver → LJM Software Installer Downloads**
3. Download the right version for your computer:
   - **Mac with M1/M2/M3 chip** → macOS ARM64 *(not sure which you have? Click Apple logo → About This Mac. If it says M1, M2, or M3 choose this one)*
   - **Mac with Intel chip** → macOS x64
   - **Windows** → Windows
4. Open the downloaded file and follow the installer prompts

---

## Step 5 — Install Required Libraries

This only needs to be done once.

### Mac — in Terminal:
```
pip3 install labjack-ljm numpy matplotlib
```

### Windows — in Command Prompt:
```
pip install labjack-ljm numpy matplotlib
```

---

## Step 6 — Run the Program

### Mac — in Terminal:
```
cd ~/Desktop/concrete-viscosity-meter && python3 concrete_viscosity.py
```

### Windows — in Command Prompt:
```
cd %USERPROFILE%\Desktop\concrete-viscosity-meter && python concrete_viscosity.py
```

---

## Using the Program

When the program starts you will see:

```
1. Start new test run
2. Manage baselines
3. View all runs
4. View runs by mix
5. Exit
```

### First time only — taking a baseline
The first time you run a test the program will ask you to take a baseline reading. This is just the motor running with nothing in the reservoir.

1. Turn the motor on with the reservoir **empty**
2. Follow the prompts on screen
3. Give the setup a name like `Anchor-15RPM`
4. The baseline is saved — you won't need to do this again unless you change the motor speed or impeller

### Every test run
1. Select **1** from the menu
2. If nothing has changed with the setup, press **1** to reuse the existing baseline
3. Select your mix from the list or type a new one
4. Enter the temperature and humidity when asked
5. Press **Enter** to start recording then add your concrete to the reservoir
6. Press **Ctrl+C** when the concrete has settled
7. A graph will appear and a PNG will be saved to your Desktop automatically

### Results
After each run the program shows:
- **Viscosity index** — how much thicker the concrete is compared to the empty baseline. A higher number means thicker concrete
- **Load increase %** — same thing expressed as a percentage
- A graph comparing this run to all previous runs

All data is automatically saved to **viscosity_log.csv** on your Desktop so nothing is lost between sessions.

---

## Saving Your Data to the Repo

After running tests you should push your updated data file to the repo so the rest of the team can see it.

### Mac — in Terminal:
```
cd ~/Desktop/concrete-viscosity-meter
cp ~/Desktop/viscosity_log.csv .
cp ~/Desktop/viscosity_baselines.csv .
git add viscosity_log.csv viscosity_baselines.csv
git commit -m "Add test data"
git push
```

### Windows — in Git Bash:
```
cd ~/Desktop/concrete-viscosity-meter
cp ~/Desktop/viscosity_log.csv .
cp ~/Desktop/viscosity_baselines.csv .
git add viscosity_log.csv viscosity_baselines.csv
git commit -m "Add test data"
git push
```

> **First time pushing you may be asked to log into GitHub** — enter your GitHub username and password when prompted. If it asks for a token instead of a password, go to **github.com → Settings → Developer Settings → Personal Access Tokens → Generate New Token**, check the **repo** box, generate it, and paste it as your password.

### To get someone else's latest data
If a teammate pushed new data and you want to see it:

**Mac — Terminal:**
```
cd ~/Desktop/concrete-viscosity-meter && git pull
cp viscosity_log.csv ~/Desktop/
cp viscosity_baselines.csv ~/Desktop/
```

**Windows — Git Bash:**
```
cd ~/Desktop/concrete-viscosity-meter && git pull
cp viscosity_log.csv ~/Desktop/
cp viscosity_baselines.csv ~/Desktop/
```

---

## Getting Code Updates

If someone updates the program itself and you want the latest version:

### Mac — in Terminal:
```
cd ~/Desktop/concrete-viscosity-meter && git pull
```

### Windows — in Git Bash:
```
cd ~/Desktop/concrete-viscosity-meter && git pull
```
