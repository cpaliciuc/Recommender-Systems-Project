# Etapa a II-a — ghid de prezentare

**Vinyl Crate** — recomandări muzicale după artiștii preferați
Antonio-Stefan Smarandescu · Cosmin Constantin Paliciuc

Demonstrația durează **10 minute** și vorbesc **amândoi**. Ghidul urmează baremul:
pentru fiecare criteriu spune ce arătăm, unde se află în cod și ce comandă rulăm.
Instrucțiunile de instalare sunt în [README.md](../README.md).

---

## Ce s-a schimbat față de Etapa I

| Promis în Etapa I | Stare în Etapa II |
|---|---|
| Piesă → vector cu 6 caracteristici, scor `1 / (1 + d)` | Implementat ca atare, de la zero, în NumPy |
| Comparăm cu profilul cel mai apropiat | Implementat; în plus, cele 10 locuri se **împart echitabil** între artiști (vezi problema 1) |
| Fără artiștii aleși, fără versiuni repetate, max. 2 piese / artist | Implementat; versiunile repetate includ acum și „- Live”, „(Remastered)” etc. |
| Un motiv scurt pentru fiecare recomandare | Artistul cel mai apropiat + cele 2 caracteristici care se potrivesc cel mai bine |
| Cold start: alegi artiști, „Calm”, listă variată | Mood la înregistrare, preseturi Calm / Surprise, listă pe toată plaja de energie |
| Feedback: mutăm profilul, eliminăm „Nu-mi place” | EMA α = 0,3; fiecare piesă apreciată devine referință; explorare după 3 respingeri fără like |
| Precision@10: Top 10 personalizat vs. aleatoriu, cu voluntari | Test orb în aplicație, rezultate salvate și agregate în Supabase |
| Python, pandas, NumPy, Streamlit | Python + FastAPI pentru backend, React pentru interfață, Supabase pentru conturi și date |

---

## 1. Funcționalitate și pipeline de date (30p)

### Tipul sistemului

Filtrare **bazată pe conținut** (content-based), implementată de la zero. Nu folosim
date despre alți utilizatori, deci un utilizator nou primește recomandări personale
din prima.

### Logica de calcul (pseudocod)

```
profil(artist) = media vectorilor tuturor pieselor artistului

referințe = profilurile artiștilor aleși (minus cei dezactivați)
          + ultimele 10 piese apreciate (fiecare cu sunetul ei, nu media artistului)
          + vectorul utilizatorului, după ce feedbackul l-a mutat
dacă nu există nicio referință: câte o piesă pe fiecare bandă de energie   (cold start)

pentru fiecare piesă t:
    d(t)    = min peste referințe r din ||t - r||      (distanța euclidiană, 6 dimensiuni)
    scor(t) = 1 / (1 + d(t))

eliminăm: artiștii aleși, cei ai pieselor apreciate, cei dezactivați, piesele
          respinse sau deja apreciate, versiunile repetate
Deep Cuts: păstrăm doar artiștii din long tail
sortăm după scor; maximum 2 piese per artist
împărțim cele 10 locuri echitabil: cea mai bună piesă a fiecărei referințe, apoi a doua...
dacă a respins ≥ 3 piese și n-a apreciat nimic: 3 locuri explorează alte stări (rotativ)
motiv(t) = referința cea mai apropiată + cele 2 caracteristici cele mai apropiate
```

Cod: `backend/app/services/recommender.py`, funcția `recommend`.

### Datasetul

**Spotify 1.2M+ Songs** (Rodolfo Figueroa, Kaggle) — fișierul `tracks_features.csv` are
1.204.025 de rânduri și 24 de coloane. După curățare rămân 1.204.022 de piese și 83.539 de
artiști.

```bash
.venv/bin/python backend/scripts/dataset_report.py
```

Scriptul afișează valori reale (Testify, Guerrilla Radio, One Step Closer, Come Away
With Me), profiluri de artist și **cazurile particulare**:

| Caz particular | Cât de des apare | Cum îl tratăm |
|---|---|---|
| Tempo 0 BPM (beat nedetectat) | 2.777 piese | Valoare lipsă → mediana tempoului detectat (116,9 BPM) |
| Coloana `popularity` | nu există în CSV | Long tail măsurat prin mărimea catalogului artistului |
| Mai mulți artiști pe piesă | 277.736 piese | Primul din listă e artistul principal |
| Aceeași piesă în mai multe versiuni | 113.538 ascunse | „Song - Live”, „Song (Remastered)” → păstrăm titlul simplu |
| Credite care nu sunt artiști | Various Artists (2.027) … | Excluse din preseturi |
| Catalog dominat de muzică clasică | Bach 9.473 de piese, Beethoven 5.710 | Preseturile pornesc de la o listă de artiști cunoscuți |
| An de lansare 0 / valori lipsă | 10 / 3 rânduri | Doar afișare / eliminate |

### Modelul utilizatorului

| Ce colectăm | Unde | La ce folosește |
|---|---|---|
| Nume afișat | `profiles` | Doar salut |
| Grupă de vârstă (nu data nașterii) | `profiles` | Nu influențează recomandările |
| Mood-uri | `profiles` | Vectorul de pornire și artiștii propuși |
| Artiști aleși, dezactivați, Deep Cuts | `sessions` | Referințele pentru scor |
| Vectorul de gust + vectorul de pornire | `taste_profiles` | 6 numere, actualizate la fiecare like |
| Like / dislike | `feedback` | Mută vectorul, adaugă referințe, elimină piese |
| Răspunsurile din testul orb | `evaluations` | Precision@10 |

Fiecare tabel are **row-level security**: un utilizator își vede doar propriile rânduri.
Browserul nu accesează direct baza de date. Backendul verifică tokenul Supabase și face
fiecare interogare cu rolul `authenticated`, deci politicile RLS se aplică și aici.

---

## 2. Flow-uri, cold start și long tail (30p)

Toate cele trei scenarii rulează direct pe catalog, cu același motor ca aplicația:

```bash
.venv/bin/python backend/scripts/demo_scenarios.py        # sau 1 / 2 / 3
```

### Scenariul 1 — Utilizator nou (cold start)

- **Fără nimic** (fără artiști, fără mood): nu ghicim un gust. Lista acoperă toată plaja
  de energie (0,05 → 0,94), cu tempouri alternante și artiști cunoscuți.
- **Mood „Calm” la înregistrare** → vector de pornire (energie 0,28, acustic 0,62) și
  artiști propuși: Miles Davis, Simon & Garfunkel, Ella Fitzgerald, Neil Young, Elvis Presley.
- **Un singur artist** e suficient pentru o listă personalizată completă.

### Scenariul 2 — Evoluția recomandărilor după interacțiuni

- Utilizatorul alege Rage Against The Machine. Runda 0: 10/10 piese „aproape de RATM”.
- Dă like la **3 piese acustice de Elliott Smith** (o anumită categorie de piese).
  Vectorul se mută: acousticness **+0,59**, energy **−0,32**.
- Dă „Nu-mi place” la prima recomandare.
- Runda 1: câte 2 locuri pentru RATM, pentru profilul mutat și pentru fiecare dintre cele
  3 piese apreciate („Because you liked … by Elliott Smith”). Rămân doar 2 piese din
  runda 0, iar piesa respinsă nu mai apare.

### Scenariul 3 — Mai mulți artiști + long tail

- RATM + Norah Jones, **doar după scor**: 10/10 piese RATM, iar Norah Jones dispare.
- **Cu împărțire echitabilă**: 5 + 5.
- **Deep Cuts**: mediana catalogului artiștilor recomandați scade de la 46 la 18 piese,
  iar din long tail vin 10/10 piese, față de 5/10.

### Probleme întâlnite și cum le-am rezolvat

1. **Un artist acapara toată lista.** Regula „cel mai apropiat profil” favorizează zona
   mai densă a spațiului. Soluția: împărțirea echitabilă a locurilor între referințe
   (`allocate_fairly`).
2. **Preseturile propuneau doar compozitori clasici**, pentru că artiștii erau sortați după
   mărimea catalogului. Soluția: o listă de artiști cunoscuți din toate genurile. Mood-ul
   alege dintre ei după profilul audio real.
3. **Tempo 0** trăgea profilurile în jos pe axa tempo. Soluția: îl tratăm ca valoare lipsă.
4. **Versiuni Live / Remastered** în Top 10. Soluția: normalizăm titlul înainte de deduplicare.
5. **Lipsește coloana de popularitate.** Soluția: long tail măsurat prin mărimea
   catalogului artistului.
6. **Metrica veche era circulară.** Relevanța se calcula pe piesele artiștilor aleși, deși
   exact acei artiști sunt excluși din recomandări. Am înlocuit-o cu testul orb promis în
   Etapa I.
7. **Feedbackul îndepărta lista de ce plăcuse utilizatorului.** Un like adăuga ca referință
   media întregului catalog al artistului piesei. O piesă rock a unui cantautor folk nu
   spune nimic despre restul discurilor lui. Soluția: referința este piesa apreciată
   însăși (ultimele 10 like-uri).
8. **Un utilizator cu artiști de pornire nepotriviți rămânea blocat**: respingerile doar
   elimină piese, fără să arate direcția. Soluția: după 3 respingeri fără niciun like,
   3 locuri explorează alte stări (energie × valence × dansabilitate), rotativ.

---

## 3. Demonstrația live (25p) — scenariu de 10 minute

**Înainte de prezentare (cu 15 minute înainte):**

```bash
.venv/bin/python backend/scripts/reset_demo_account.py          # contul de test pornește de la zero
.venv/bin/python -m uvicorn backend.app.main:app --port 8000     # terminal 1
npm --prefix frontend run dev -- --host 127.0.0.1                # terminal 2
```

- Deschide `http://127.0.0.1:5173` și verifică `http://localhost:8000/api/health`.
- Ține un terminal pregătit pentru `demo_scenarios.py` și `dataset_report.py`.
- Fă testul orb din timp cu câțiva voluntari, ca media să aibă mai mulți participanți.

Împărțirea pe vorbitori e doar o propunere; o puteți schimba.

| Timp | Cine | Ce arătăm |
|---|---|---|
| 0:00–1:30 | Antonio | Ideea, tipul sistemului, pseudocodul (README sau acest document) |
| 1:30–3:00 | Cosmin | `dataset_report.py`: exemple reale, cazuri particulare, long tail |
| 3:00–5:00 | Antonio | **Live, cold start:** autentificare cu contul de test → onboarding → preset „Calm” → „Build my Home” → motivele de pe carduri |
| 5:00–6:30 | Cosmin | **Live, feedback:** like la 2–3 piese, dislike la una → lista se actualizează imediat, cu piese „Because you liked …” și „Close to the taste your likes shaped”; discul din dreapta-jos arată cum s-a mutat profilul |
| 6:30–7:30 | Antonio | **Live, Deep Cuts** → „Tune your taste”: dezactivarea unui artist |
| 7:30–9:00 | Cosmin | **Live, „How am I doing?”**: testul orb, Precision@10 personal vs. aleatoriu, media participanților |
| 9:00–10:00 | Amândoi | `demo_scenarios.py 3`: problema „un artist acaparează lista” și cum am rezolvat-o; întrebări |

Dacă rețeaua cade, recomandările și scenariile merg în continuare. Lipsesc doar
copertele și previzualizările de la Deezer, iar aplicația afișează placeholder-ul pentru ele.

---

## 4. Cod, repository și documentație (15p)

- Verificări: `unittest` (40 de teste offline), `compileall`, `npm run build`,
  `e2e_check.py` (API live cu contul de test). Comenzile sunt în README, secțiunea „Checks”.
- `verify_cache.py` arată că varianta cu cache dă exact aceleași recomandări ca pandas
  (0,3 s față de 20 s).
- Fără secrete în repository: `.env` sunt git-ignored. Browserul primește doar cheia
  publishable, iar parola bazei de date stă doar în `backend/.env`.
- **Pe Moodle:** un fișier `.txt` cu link-ul repository-ului GitHub. Dacă repository-ul e
  privat, cereți username-ul cadrului didactic și dați-i acces.

---

## Întrebări probabile

**De ce distanța euclidiană și nu similaritatea cosinus?**
Toate caracteristicile sunt pe aceeași scară 0–1, iar diferențele absolute contează:
energie 0,2 față de 0,9 înseamnă sunete diferite. Cosinusul ar trata două piese ca
apropiate dacă au aceleași proporții între caracteristici, chiar și la niveluri foarte
diferite.

**De ce scor = 1 / (1 + d)?**
Transformă distanța într-o similaritate între 0 și 1, care scade monoton cu distanța și
e ușor de afișat ca procent.

**De ce α = 0,3 la feedback?**
Un like mută vizibil profilul, iar trei like-uri consecutive într-o direcție îl schimbă
substanțial (scenariul 2: acousticness +0,59). Totuși, un singur like nu șterge alegerile
inițiale. Valoarea e o decizie de produs, încă deschisă.

**Cum tratați un utilizator nou?**
Prin trei mecanisme, de la cel mai puțin la cel mai mult informat: plaja de energie
(când nu știm nimic), vectorul de mood și preseturile, apoi alegerea unui artist
(un singur artist e suficient).

**Ce e long tail-ul aici?**
Artiștii cu cel mult 33 de piese în catalog, adică pragul sub care se află jumătate
dintre piese. Sunt 91,7% dintre artiști. Folosim mărimea catalogului pentru că datasetul
nu are coloană de popularitate.

**Cum știți că recomandările sunt relevante?**
Prin testul orb: participantul nu știe care piese sunt personalizate și care aleatorii.
Precision@10 se calculează pe fiecare listă. Rezultatele agregate apar în aplicație.
