# Tabroom — Guitar Pro TAB Player

Guitar Proの譜面を読み込んで再生するPython製Webアプリです。FluidSynthとFluidR3 Monoのサンプル音源で、ギター、ベース、GM楽器を鳴らします。

## 起動方法

1. ZIPをダウンロードして展開します。
2. 展開したフォルダーをVS Codeで開きます。
3. ターミナルで次を実行します。

   ```powershell
   python -m pip install Flask PyGuitarPro
   python app.py
   ```

4. `http://127.0.0.1:5000` を開きます。

初回起動時はインターネット接続が必要です。約119MBのSoundFontと再生エンジンを自動取得し、`static/vendor/`に保存します。2回目以降は再ダウンロードしません。

対応形式は`.gp`、`.gp3`、`.gp4`、`.gp5`です。各ライブラリとSoundFontのライセンス表記は`static/vendor/`にあります。
