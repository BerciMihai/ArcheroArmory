# ArcheroArmory

ArcheroArmory este o aplicatie web locala pentru organizarea progresului din Archero. Ofera un dashboard unificat pentru eroi, echipamente, rune, relicve, companioni si build-uri, cu o interfata responsive inspirata de joc.

## Functionalitati implementate

- dashboard Bootstrap 5 responsive, cu navigatie laterala;
- sectiuni pentru Dashboard, Heroes, Equipment, Runes, Relics, Pets, Builds si Settings;
- evidenta eroilor, nivelului, raritatii, elementului si eroului activ;
- colectii comune pentru echipamente, rune, relicve si pets;
- filtrare instantanee a colectiilor cu HTMX;
- build-uri asociate eroilor;
- sumar de progres si statistici pe dashboard;
- date demonstrative initializate idempotent la pornire;
- endpoint de sanatate la `/health`;
- documentatie OpenAPI interactiva la `/docs`;
- schema SQLite versionata prin migrari Alembic;
- test automat pentru endpoint-ul de sanatate si dashboard.

## Stack tehnic

- Python 3.11+
- FastAPI
- Jinja2
- HTMX
- Bootstrap 5 si Bootstrap Icons
- SQLAlchemy 2
- SQLite
- Alembic
- Uvicorn
- Pytest si HTTPX

## Structura proiectului

```text
ArcheroArmory/
|-- app/
|   |-- main.py                 # aplicatia FastAPI si rutele UI
|   |-- config.py               # configurare din variabile de mediu
|   |-- database.py             # engine si sesiuni SQLAlchemy
|   |-- models.py               # modelele bazei de date
|   |-- seed.py                 # date demo idempotente
|   |-- static/css/app.css      # tema dashboard-ului
|   `-- templates/              # layout, pagini si partiale HTMX
|-- alembic/
|   |-- env.py                  # configurarea migrarilor
|   `-- versions/               # istoricul schemei
|-- tests/test_app.py           # teste de integrare de baza
|-- .env.example                # configurare locala demonstrativa
|-- alembic.ini
|-- requirements.txt
|-- start.ps1                   # migrare si pornire pe Windows
`-- run_server.cmd              # pornire directa pe portul 8092
```

Bazele de date, mediile virtuale, fisierele `.env`, logurile, importurile si backup-urile locale sunt excluse din Git.

## Instalare pe Windows

### 1. Cerinte

Instaleaza Python 3.11 sau o versiune mai noua si Git. Verifica instalarea:

```powershell
py --version
git --version
```

### 2. Cloneaza repository-ul

```powershell
git clone https://github.com/BerciMihai/ArcheroArmory.git
cd ArcheroArmory
```

### 3. Creeaza si activeaza mediul virtual

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Daca PowerShell blocheaza scriptul de activare, permite scripturile locale numai pentru utilizatorul curent:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### 4. Instaleaza dependentele

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 5. Configureaza aplicatia

Configurarea implicita functioneaza fara un fisier `.env`. Pentru personalizare, copiaza exemplul si modifica doar valorile locale:

```powershell
Copy-Item .env.example .env
```

Variabile disponibile:

| Variabila | Rol | Valoare demonstrativa |
|---|---|---|
| `APP_NAME` | Numele afisat al aplicatiei | `ArcheroArmory` |
| `DATABASE_URL` | Conexiunea SQLAlchemy | `sqlite:///./archero_armory.db` |
| `HOST` | Adresa locala de ascultare | `127.0.0.1` |
| `PORT` | Portul serverului | `8092` |

Nu publica fisierul `.env` si nu introduce secrete in `.env.example`.

### 6. Initializeaza baza de date

```powershell
python -m alembic upgrade head
```

Comanda creeaza sau actualizeaza baza SQLite locala. Fisierul bazei de date nu este urmarit de Git.

### 7. Porneste aplicatia pe portul 8092

```powershell
python -m uvicorn app.main:app --host 127.0.0.1 --port 8092
```

Alternativ, scriptul de pornire aplica mai intai migrarile:

```powershell
.\start.ps1
```

Deschide:

- aplicatia: http://127.0.0.1:8092
- documentatia API: http://127.0.0.1:8092/docs
- health check: http://127.0.0.1:8092/health

## Teste

```powershell
python -m pytest -q
```

Testele folosesc o baza SQLite locala separata, exclusa din Git.

## Status actual

Proiectul este un MVP functional: dashboard-ul, navigatia, persistenta SQLAlchemy, migrarea initiala, datele demo, filtrarea HTMX si rutele principale sunt operationale. Actiunile de adaugare si meniurile de editare sunt momentan elemente de interfata si nu salveaza inca modificari.

## Functionalitati planificate

- operatii complete de creare, editare si stergere pentru toate colectiile;
- formulare si validare HTMX fara reincarcarea paginii;
- configurator vizual de build-uri si sloturi de echipament;
- compararea statisticilor dintre build-uri;
- import si export JSON/CSV;
- autentificare optionala pentru instalari partajate;
- teste suplimentare pentru rute, modele si migrari;
- eliminarea dependentelor CDN prin livrarea locala a asset-urilor frontend.
