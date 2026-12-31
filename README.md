# onem2m-semantic-group-manager

A oneM2M Semantic Group Manager (SGM) that automatically selects devices by their semantic descriptions and operation compatibility, keeps group members up to date, and controls each group through a single fanOutPoint request. This project includes simulated devices and a web dashboard running on Eclipse OM2M 1.4.1.

---

## 📁 Project Structure

```
.
├── src/
│   ├── sgm/                 # SGM core (semantic matching, compatibility check, group update)
│   ├── dashboard.py         # Dashboard backend
│   ├── device_simulator.py  # Simulated devices (AE)
│   ├── device_ae.py         # Command handling and ACK reporting of a simulated AE
│   ├── group_manager.py     # Group and fanOutPoint operations
│   └── om2m_client.py       # oneM2M HTTP client
├── web/dashboard.html       # Dashboard web page
├── scripts/                 # Executable scripts (dashboard, SGM, devices, admin)
├── config/                  # Devices, tasks and group definitions
├── semantics/               # Ontology and device descriptions (RDF / Turtle)
├── tests/                   # Unit tests
├── docs/                    # Detailed guide, API and test records
├── docker/                  # Docker images (optional)
├── requirements.txt         # Dependencies
└── README.md                # Project description (this file)
```

---

## 🚀 Usage

Requires Python 3.11+, Java 8 and an Eclipse OM2M 1.4.1 IN-CSE (not included in this repository).

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Start OM2M

Run this in the OM2M IN-CSE product folder and keep the terminal open:

```bash
sh start.sh
```

### 3. Check the connection

```bash
python -m scripts.verify_platform
```

All 8 required features should show `PASS`. `SemanticDescriptor` shows `UNVERIFIED_OPTIONAL` because OM2M 1.4.1 does not support it; descriptions are stored in a `desc` container instead.

### 4. Start the dashboard

```bash
python -m scripts.dashboard
```

Open http://localhost:8501 after `Dashboard ready` appears. You can:

- Turn the lighting, IT device and temperature groups on or off
- Add your own devices and groups
- Change a device's floor, command format or supported operations and watch the groups update

Press `Ctrl+C` to stop. The resources created in this session are removed automatically.

### 5. Run the SGM, devices and admin separately (optional)

Stop the dashboard first, then run each command in its own terminal:

```bash
python -m scripts.run_sgm --groups --clean
```

```bash
python -m scripts.run_devices --devices config/group_devices.json
```

```bash
python -m scripts.admin send it2fCls --operation turnOff
```

### 6. Run the tests

```bash
python -m unittest discover -s tests
```

---

## 📖 Documentation

- [Detailed guide](docs/guide.md) (Docker setup, all commands, differences from the proposal)
- [API and data formats](docs/api.md)
- [SGM modules](src/sgm/README.md)
