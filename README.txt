Tabroom Guitar Pro Player

1. Download the project ZIP from GitHub and extract it to a folder on your Windows PC.
2. Open that folder in Visual Studio Code.
3. In the VS Code terminal, run:
       python -m pip install Flask PyGuitarPro
       python app.py
4. Open http://127.0.0.1:5000 in your browser.

The first launch needs an internet connection to download the FluidR3 Mono
SoundFont (about 119 MB) and the browser synthesizer files. They are saved in
static/vendor and reused on later launches.

License notices for the SoundFont and synthesizer libraries are included in
static/vendor.
