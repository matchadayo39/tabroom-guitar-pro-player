"""
Tabroom: Guitar ProのTABを表示・再生するWebアプリ。

初回起動時にFluidR3 Mono SoundFontとFluidSynthのブラウザ用ファイルを自動取得します。
取得後は static/vendor/ に保存され、次回から再ダウンロードされません。

必要なパッケージ:
    python -m pip install Flask PyGuitarPro

起動:
    python app.py
    ブラウザで http://127.0.0.1:5000 を開く

対応形式: Guitar Pro 3 / 4 / 5（.gp3 / .gp4 / .gp5）、7 / 8（.gp）
"""

import os
import hashlib
import io
import struct
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import guitarpro
from flask import Flask, jsonify, request
from guitarpro.models import GPException
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

ALLOWED_EXTENSIONS = {".gp", ".gp3", ".gp4", ".gp5"}
PITCH_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
AUDIO_VENDOR_DIR = Path(__file__).resolve().parent / "static" / "vendor"
SOUNDFONT_URL = (
    "https://media.githubusercontent.com/media/garpin7/FluidR3Mono_GM/"
    "master/FluidR3Mono_GM2.SF2"
)
SOUNDFONT_SHA256 = "a54a4b9bdc7401a3a7ae153450f7f39fab2f8bb8c9102c68e9052860dfe466d3"
SYNTHESIZER_PACKAGE_URL = (
    "https://registry.npmjs.org/js-synthesizer/-/js-synthesizer-1.13.0.tgz"
)

PAGE = r"""<!doctype html>
<html lang="ja">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#11130f">
  <title>Tabroom — Guitar Pro Player</title>
  <style>
    :root{color-scheme:dark;--bg:#11130f;--surface:#1a1d18;--surface2:#20231d;--line:#30342d;--muted:#92978d;--text:#f0f1eb;--accent:#c1f17b;--mono:ui-monospace,SFMono-Regular,Consolas,monospace;font-family:system-ui,-apple-system,"Noto Sans JP",sans-serif}
    *{box-sizing:border-box}body{margin:0;min-height:100vh;background:radial-gradient(ellipse at 50% 20%,#20251b 0,var(--bg) 46rem);color:var(--text)}
    button,input,select{font:inherit}button{color:inherit}.app{width:min(1050px,calc(100% - 32px));margin:auto}
    header{height:68px;display:flex;align-items:center;justify-content:space-between;border-bottom:1px solid #ffffff0c}
    .brand{display:flex;gap:10px;align-items:center;font-size:19px;font-weight:700;letter-spacing:-.6px}.brand-mark{width:29px;height:29px;border-radius:9px;display:grid;place-items:center;background:var(--accent);color:#141810}
    .brand-dot,h1 span{color:var(--accent)}.format{font:11px var(--mono);color:var(--muted)}.intro{text-align:center;padding:50px 0 28px}
    .eyebrow,.control-label{color:var(--muted);letter-spacing:.13em;font:10px var(--mono);margin:0}.intro .eyebrow{color:var(--accent)}
    h1{margin:12px 0 8px;font-size:clamp(32px,5vw,46px);letter-spacing:-.06em;font-weight:650}.intro-copy{color:var(--muted);margin:0;font-size:14px}
    .upload{min-height:145px;border:1px dashed #515748;background:#1b2018a8;border-radius:13px;display:flex;align-items:center;justify-content:center;gap:16px;position:relative;transition:.2s}
    .upload.drag{border-color:var(--accent);background:#c1f17b0d}.upload-icon{width:44px;height:44px;border:1px solid #3a4331;border-radius:11px;display:grid;place-items:center;color:var(--accent)}
    .upload-icon svg{width:22px;fill:none;stroke:currentColor;stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}.upload strong{font-size:14px}
    .upload p{margin:5px 0 0;color:var(--muted);font-size:12px}.browse{color:var(--accent);cursor:pointer;text-decoration:underline;text-underline-offset:3px}
    #file-input{display:none}.file-types{color:#747a70;font:9px var(--mono);position:absolute;right:15px;bottom:13px}
    .error{margin-top:12px;padding:12px 15px;border:1px solid #693d35;border-radius:8px;background:#3a201b;color:#ffc2b3;font-size:13px}
    .player{margin-top:16px;background:var(--surface);border:1px solid #ffffff0d;border-radius:13px;overflow:hidden;box-shadow:0 20px 70px #0002}
    .song{padding:19px 22px;display:flex;align-items:center;gap:14px}.art{width:48px;height:48px;flex:none;border-radius:9px;display:grid;place-items:center;color:var(--accent);font-size:26px;background:linear-gradient(135deg,#343f28,#22291e);border:1px solid #58624445}
    .song-info{min-width:0;flex:1}.song h2{margin:4px 0 1px;font-size:17px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}.artist{margin:0;font-size:11px;color:var(--muted)}
    .replace,.reset{border:1px solid var(--line);background:transparent;color:#c0c5ba;border-radius:6px;padding:8px 11px;font-size:11px;cursor:pointer}
    .toolbar{min-height:62px;padding:10px 22px;background:var(--surface2);border-block:1px solid #ffffff08;display:flex;align-items:center;gap:25px}
    .track-picker,.tempo,.volume{display:flex;align-items:center;gap:8px}.track-picker{flex:1}.toolbar .control-label{white-space:nowrap}
    select{background:#171a15;border:1px solid var(--line);color:var(--text);border-radius:5px;padding:7px 25px 7px 9px;font-size:11px;min-width:125px;max-width:230px}
    .tempo{gap:5px}.tempo>.control-label{margin-right:5px}.tempo>button:not(.reset){width:25px;height:27px;padding:0;border:1px solid var(--line);border-radius:5px;background:#171a15;cursor:pointer}
    #tempo-input{width:42px;text-align:center;color:var(--text);background:transparent;border:0;padding:5px 0;font:12px var(--mono)}
    #tempo-input::-webkit-inner-spin-button{appearance:none}.bpm{font:9px var(--mono);color:var(--muted);margin-right:2px}.reset{padding:5px 7px;font-size:10px}
    .volume input{width:76px;accent-color:var(--accent)}.tab-heading{display:flex;align-items:center;justify-content:space-between;padding:15px 22px 10px}
    .tab-heading>div{display:flex;align-items:center;gap:11px}.subtle,.position{color:#73796e;font:10px var(--mono)}
    .scroller{max-height:335px;min-height:110px;overflow:auto;margin:0 14px;padding:6px 8px 17px;outline:none;scrollbar-color:#40473b transparent;scrollbar-width:thin}
    .tab-content{min-width:max-content}.tab-row{display:grid;grid-template-columns:39px 1fr;min-height:35px;align-items:center}
    .string-label{color:#a0a698;font:10px var(--mono);text-align:center}.string-line{position:relative;height:1px;background:#555b50;min-width:100%}
    .string-line:before{content:"";position:absolute;left:0;top:-5px;height:11px;width:1px;background:#72786a}
    .fret{position:absolute;transform:translate(-50%,-50%);top:50%;min-width:22px;height:21px;padding:2px 3px;display:grid;place-items:center;background:var(--surface);color:#e8ebdf;border-radius:5px;font:11px var(--mono);z-index:1}
    .fret.active{background:var(--accent);color:#172010;box-shadow:0 0 16px #c1f17750}.measure-line{position:absolute;top:-8px;height:16px;border-left:1px solid #363b32}
    .measure-number{position:absolute;top:-22px;color:#6f756a;font:9px var(--mono)}
    .transport{min-height:79px;padding:12px 22px;display:flex;align-items:center;gap:15px;background:#171a15;border-top:1px solid #ffffff0a}
    .transport button{border:0;display:grid;place-items:center;cursor:pointer}.stop{background:transparent;color:#a0a597;padding:8px}.stop svg{width:16px;fill:currentColor}
    .play{width:39px;height:39px;border-radius:50%;background:var(--accent);color:#172010}.play svg{width:17px;fill:currentColor}
    .timeline{flex:1;min-width:40px}.time-labels{display:flex;justify-content:space-between;color:#92978d;font:9px var(--mono);margin-bottom:4px}
    #seek{display:block;width:100%;height:4px;margin:0;accent-color:var(--accent);cursor:pointer}
    .metro{display:flex;align-items:center;gap:5px;padding:6px 0 6px 8px;background:transparent;color:#989e92;font-size:10px}
    .metro[aria-pressed=true]{color:var(--accent)}.metro svg{width:17px;fill:none;stroke:currentColor;stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}
    .audio-status{color:#8f9687;text-align:center;font:10px var(--mono);padding:0 12px 12px}
    footer{color:#71766d;text-align:center;font-size:10px;padding:20px 0 32px}
    @media(max-width:700px){.app{width:calc(100% - 24px)}.intro{padding:38px 0 23px}.upload{min-height:135px;padding:22px 12px 35px;gap:12px}.upload strong{font-size:12px}.file-types{right:50%;transform:translateX(50%);white-space:nowrap}
      .song{padding:15px}.toolbar{padding:12px 15px;gap:12px;flex-wrap:wrap}.track-picker{flex:1 1 100%}.track-picker select{flex:1;max-width:none}.tempo{flex:1}.tempo>.control-label{display:none}.volume input{width:60px}.tab-heading{padding:13px 15px 9px}.scroller{margin:0 7px}.transport{padding:11px 12px;gap:9px}.metro span{display:none}}
  </style>
</head>
<body>
<main class="app">
  <header><div class="brand"><span class="brand-mark">T</span><span>tabroom<span class="brand-dot">.</span></span></div><span class="format">Guitar Pro Player</span></header>
  <section class="intro"><p class="eyebrow">YOUR TAB, IN MOTION</p><h1>譜面を、<span>鳴らそう。</span></h1><p class="intro-copy">Guitar Proファイルを読み込んで、タブ譜を見ながら再生。</p></section>
  <section class="upload" id="drop-zone">
    <div class="upload-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 16V4m0 0L7.5 8.5M12 4l4.5 4.5M5 14v5h14v-5"/></svg></div>
    <div><strong>GPファイルをここにドロップ</strong><p>または <label class="browse" for="file-input">ファイルを選択</label></p></div>
    <span class="file-types">.GP · .GP3 · .GP4 · .GP5 · 最大20MB</span><input id="file-input" type="file">
  </section>
  <div class="error" id="error" role="alert" hidden></div>
  <section class="player" id="player" hidden>
    <div class="song"><div class="art" aria-hidden="true">♪</div><div class="song-info"><p class="eyebrow">NOW LOADED</p><h2 id="song-title">—</h2><p id="artist" class="artist"></p></div><button class="replace" id="replace">別のファイル</button></div>
    <div class="toolbar">
      <label class="track-picker"><span class="control-label">TRACK</span><select id="track-select" aria-label="トラックを選択"></select></label>
      <div class="tempo"><span class="control-label">TEMPO</span><button id="tempo-down" aria-label="テンポを下げる">−</button><input id="tempo-input" type="number" min="30" max="300" value="120" aria-label="テンポ BPM"><span class="bpm">BPM</span><button id="tempo-up" aria-label="テンポを上げる">+</button><button class="reset" id="tempo-reset">元に戻す</button></div>
      <label class="volume"><span class="control-label">VOLUME</span><input id="volume-input" type="range" min="0" max="100" value="70" aria-label="音量"></label>
    </div>
    <div class="tab-heading"><div><span class="control-label">GUITAR TAB</span><span id="track-subtitle" class="subtle"></span></div><span id="position" class="position">小節 1</span></div>
    <div class="scroller" id="scroller" tabindex="0" aria-label="タブ譜表示"><div class="tab-content" id="tab-content"></div></div>
    <div class="transport">
      <button class="stop" id="stop" aria-label="停止"><svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="1"/></svg></button>
      <button class="play" id="play" aria-label="再生"><svg viewBox="0 0 24 24"><path d="m8 5 12 7-12 7z"/></svg></button>
      <div class="timeline"><div class="time-labels"><span id="current-time">0:00</span><span id="total-time">0:00</span></div><input id="seek" type="range" min="0" max="1000" value="0" aria-label="再生位置"></div>
      <button class="metro" id="metro" aria-pressed="false" title="メトロノーム"><svg viewBox="0 0 24 24"><path d="M12 3 5 21h14L12 3Zm0 5v7m0 0 4-3"/></svg><span>クリック</span></button>
    </div>
    <div class="audio-status" id="audio-status" role="status">再生するとギター／ベース音を生成します</div>
  </section>
  <footer>FluidR3のサンプル音源をFluidSynthで再生します。<br>アップロードしたファイルは解析後に削除され、サーバーには保存されません。</footer>
</main>
<script src="/static/vendor/libfluidsynth-2.4.6.js"></script>
<script src="/static/vendor/js-synthesizer.min.js"></script>
<script>
const fileInput=document.querySelector('#file-input'),dropZone=document.querySelector('#drop-zone'),errorBox=document.querySelector('#error'),player=document.querySelector('#player'),tabContent=document.querySelector('#tab-content'),trackSelect=document.querySelector('#track-select'),tempoInput=document.querySelector('#tempo-input'),seekInput=document.querySelector('#seek'),playButton=document.querySelector('#play'),audioStatus=document.querySelector('#audio-status');
let song=null,selectedTrack=null,originalTempo=120,tempo=120,currentBeat=0,isPlaying=false,isLoadingAudio=false,startedAt=0,timer=null,audioContext=null,masterGain=null,synth=null,synthReady=null,synthChannel=0,scheduledEvents=new Set(),scheduledNoteIndexes=new Set(),metronome=false;
function showError(message){errorBox.textContent=message;errorBox.hidden=false}
function clearError(){errorBox.hidden=true;errorBox.textContent=''}
async function loadFile(file){
  if(!file)return;clearError();const formData=new FormData();formData.append('file',file);
  try{
    const response=await fetch('/api/upload',{method:'POST',body:formData}),data=await response.json();
    if(!response.ok)throw new Error(data.error||'ファイルを読み込めませんでした。');
    stopPlayback();song=data;originalTempo=Math.max(30,Math.min(300,Number(data.tempo)||120));tempo=originalTempo;currentBeat=0;
    document.querySelector('#song-title').textContent=data.title;document.querySelector('#artist').textContent=data.artist||file.name;tempoInput.value=tempo;
    trackSelect.replaceChildren();data.tracks.forEach(track=>{const option=document.createElement('option');option.value=track.index;option.textContent=track.name;trackSelect.append(option)});
    selectedTrack=data.tracks[0];renderTab();player.hidden=false;
  }catch(error){showError(error.message)}finally{fileInput.value=''}
}
function renderTab(){
  if(!selectedTrack)return;tabContent.replaceChildren();const track=selectedTrack,duration=Math.max(song.durationBeats,4),pixelPerBeat=72,tabWidth=Math.max(640,Math.ceil(duration*pixelPerBeat)),tuning=track.tuning;
  document.querySelector('#track-subtitle').textContent=`${track.strings} strings · ${tuning.join('  ')}`;
  const group=document.createElement('div');group.style.position='relative';group.style.width=`${tabWidth}px`;
  for(let n=1;n<=track.strings;n++){const row=document.createElement('div');row.className='tab-row';const label=document.createElement('span');label.className='string-label';label.textContent=tuning[n-1]||'';const line=document.createElement('div');line.className='string-line';line.style.width=`${tabWidth}px`;row.append(label,line);group.append(row)}
  const starts=track.measureStarts.length?track.measureStarts:[0],staffStart=39;
  starts.forEach((start,measure)=>{const x=staffStart+start*pixelPerBeat,line=document.createElement('span');line.className='measure-line';line.style.left=`${x}px`;line.dataset.measure=measure;group.append(line);const number=document.createElement('span');number.className='measure-number';number.style.left=`${x+4}px`;number.textContent=measure+1;group.append(number)});
  track.events.forEach((event,index)=>{const rowY=Math.max(1,Math.min(track.strings,event.string)),marker=document.createElement('span');marker.className='fret';marker.textContent=event.fret;marker.dataset.eventIndex=index;marker.dataset.start=event.start;marker.style.left=`${staffStart+event.start*pixelPerBeat}px`;marker.style.top=`${(rowY-1)*35+17}px`;group.append(marker)});
  tabContent.append(group);updatePlayhead();updateTime();
}
function getAudio(){
  if(!audioContext){audioContext=new(window.AudioContext||window.webkitAudioContext)();masterGain=audioContext.createGain();masterGain.gain.value=Number(document.querySelector('#volume-input').value)/100;masterGain.connect(audioContext.destination)}
  if(audioContext.state==='suspended')return audioContext.resume();
}
async function ensureSynth(){
  if(!synthReady){
    synthReady=(async()=>{
      await JSSynth.waitForReady();
      synth=new JSSynth.Synthesizer();
      synth.init(audioContext.sampleRate,{reverbActive:true,chorusActive:true,initialGain:.6});
      synth.setReverb(.25,.5,70,.35);
      const synthNode=synth.createAudioNode(audioContext,4096);
      synthNode.connect(masterGain);
      const response=await fetch('/static/vendor/FluidR3Mono_GM2.SF2');
      if(!response.ok)throw new Error('FluidR3のサンプル音源を読み込めません。static/vendor内のファイルを確認してください。');
      await synth.loadSFont(await response.arrayBuffer());
      return synth;
    })().catch(error=>{synthReady=null;throw error});
  }
  return synthReady;
}
function configureTrack(){
  if(!synth||!selectedTrack)return;
  synthChannel=selectedTrack.percussion?9:0;
  synth.midiSetChannelType(0,false);synth.midiSetChannelType(9,true);
  synth.midiSetChannelType(synthChannel,Boolean(selectedTrack.percussion));
  synth.midiProgramChange(synthChannel,Math.max(0,Math.min(127,Number(selectedTrack.program)||0)));
  audioStatus.textContent=`FluidR3 SoundFont · ${selectedTrack.name}`;
}
function scheduleNote(event,when,durationSeconds,channel=synthChannel){
  const delay=Math.max(0,(when-audioContext.currentTime)*1000);
  let noteOnTimer;
  noteOnTimer=setTimeout(()=>{
    scheduledEvents.delete(noteOnTimer);
    if(!isPlaying||!synth)return;
    synth.midiNoteOn(channel,event.pitch,Math.max(1,Math.min(127,Number(event.velocity)||90)));
    let noteOffTimer;
    noteOffTimer=setTimeout(()=>{
      scheduledEvents.delete(noteOffTimer);
      if(synth)synth.midiNoteOff(channel,event.pitch);
    },Math.max(40,durationSeconds*1000));
    scheduledEvents.add(noteOffTimer);
  },delay);
  scheduledEvents.add(noteOnTimer);
}
function scheduleNotes(){
  if(!isPlaying||!audioContext)return;const nowBeat=currentBeat+(audioContext.currentTime-startedAt)*tempo/60,horizon=nowBeat+.12;
  selectedTrack.events.forEach((event,index)=>{if(event.start<nowBeat||event.start>=horizon||scheduledNoteIndexes.has(index))return;const when=audioContext.currentTime+(event.start-nowBeat)*60/tempo;scheduleNote(event,when,event.duration*60/tempo);scheduledNoteIndexes.add(index)});
  if(metronome){const beat=Math.round(nowBeat);if(beat>=0&&Math.abs(nowBeat-beat)<.045&&!scheduleNotes.lastClick){scheduleNote({pitch:beat%4===0?76:77,velocity:65},audioContext.currentTime,.06,9);scheduleNotes.lastClick=beat+1}else if(Math.abs(nowBeat-beat)>=.045)scheduleNotes.lastClick=null}
}
function elapsedBeats(){return !isPlaying||!audioContext?currentBeat:Math.min(song.durationBeats,currentBeat+(audioContext.currentTime-startedAt)*tempo/60)}
function updatePlayhead(){
  if(!selectedTrack)return;const beat=elapsedBeats();
  document.querySelectorAll('.fret').forEach(marker=>{const event=selectedTrack.events[Number(marker.dataset.eventIndex)],start=Number(marker.dataset.start);marker.classList.toggle('active',beat>=start&&beat<start+Number(event.duration))});
  const starts=selectedTrack.measureStarts;let measure=starts.findIndex((start,index)=>beat>=start&&(index===starts.length-1||beat<starts[index+1]));if(measure<0)measure=starts.length-1;
  document.querySelector('#position').textContent=`小節 ${measure+1}`;document.querySelectorAll('.measure-line').forEach(line=>{line.style.borderColor=Number(line.dataset.measure)===measure?'#c1f17b':''});
}
function formatTime(seconds){const safe=Math.floor(Math.max(0,seconds));return`${Math.floor(safe/60)}:${String(safe%60).padStart(2,'0')}`}
function updateTime(){if(!song)return;const beat=elapsedBeats();document.querySelector('#current-time').textContent=formatTime(beat*60/tempo);document.querySelector('#total-time').textContent=formatTime(song.durationBeats*60/tempo);seekInput.value=song.durationBeats?Math.round(beat/song.durationBeats*1000):0}
function tick(){if(!isPlaying)return;if(elapsedBeats()>=song.durationBeats){stopPlayback();return}scheduleNotes();updatePlayhead();updateTime()}
async function startPlayback(){
  if(!song||!selectedTrack||isPlaying||isLoadingAudio)return;
  isLoadingAudio=true;audioStatus.textContent='サンプル音源を読み込み中…';
  try{
    await getAudio();await ensureSynth();configureTrack();
    if(currentBeat>=song.durationBeats)currentBeat=0;isPlaying=true;startedAt=audioContext.currentTime;
    playButton.setAttribute('aria-label','一時停止');playButton.innerHTML='<svg viewBox="0 0 24 24"><path d="M7 5h4v14H7zm6 0h4v14h-4z"/></svg>';scheduleNotes.lastClick=null;clearInterval(timer);timer=setInterval(tick,25);tick();
  }catch(error){showError(`音源の読み込みに失敗しました: ${error.message}`);audioStatus.textContent='音源を読み込めませんでした'}
  finally{isLoadingAudio=false}
}
function stopScheduledSounds(){scheduledEvents.forEach(timerId=>clearTimeout(timerId));scheduledEvents.clear();if(synth)synth.midiAllSoundsOff()}
function pausePlayback(){currentBeat=elapsedBeats();isPlaying=false;clearInterval(timer);stopScheduledSounds();scheduledNoteIndexes.clear();playButton.setAttribute('aria-label','再生');playButton.innerHTML='<svg viewBox="0 0 24 24"><path d="m8 5 12 7-12 7z"/></svg>';updatePlayhead();updateTime()}
function stopPlayback(){isPlaying=false;clearInterval(timer);stopScheduledSounds();scheduledNoteIndexes.clear();currentBeat=0;playButton.setAttribute('aria-label','再生');playButton.innerHTML='<svg viewBox="0 0 24 24"><path d="m8 5 12 7-12 7z"/></svg>';if(song){updatePlayhead();updateTime()}}
function setTempo(value){
  const nextTempo=Math.max(30,Math.min(300,Number(value)||originalTempo));if(isPlaying){currentBeat=elapsedBeats();startedAt=audioContext.currentTime;stopScheduledSounds();scheduledNoteIndexes.clear()}
  tempo=nextTempo;tempoInput.value=tempo;updateTime();
}
playButton.addEventListener('click',()=>isPlaying?pausePlayback():startPlayback());document.querySelector('#stop').addEventListener('click',stopPlayback);
document.querySelector('#tempo-down').addEventListener('click',()=>setTempo(tempo-5));document.querySelector('#tempo-up').addEventListener('click',()=>setTempo(tempo+5));
document.querySelector('#tempo-reset').addEventListener('click',()=>setTempo(originalTempo));tempoInput.addEventListener('change',()=>setTempo(tempoInput.value));
document.querySelector('#volume-input').addEventListener('input',event=>{if(masterGain)masterGain.gain.value=Number(event.target.value)/100*.22});
document.querySelector('#metro').addEventListener('click',event=>{metronome=!metronome;event.currentTarget.setAttribute('aria-pressed',String(metronome))});
trackSelect.addEventListener('change',()=>{pausePlayback();selectedTrack=song.tracks[Number(trackSelect.value)];if(synth)configureTrack();renderTab()});
seekInput.addEventListener('input',()=>{if(!song)return;const wasPlaying=isPlaying;if(wasPlaying)pausePlayback();currentBeat=Number(seekInput.value)/1000*song.durationBeats;updatePlayhead();updateTime();if(wasPlaying)startPlayback()});
document.querySelector('#replace').addEventListener('click',()=>fileInput.click());fileInput.addEventListener('change',()=>loadFile(fileInput.files[0]));
dropZone.addEventListener('dragover',event=>{event.preventDefault();dropZone.classList.add('drag')});dropZone.addEventListener('dragleave',()=>dropZone.classList.remove('drag'));
dropZone.addEventListener('drop',event=>{event.preventDefault();dropZone.classList.remove('drag');loadFile(event.dataTransfer.files[0])});
document.addEventListener('keydown',event=>{if(event.code==='Space'&&!['INPUT','SELECT','BUTTON'].includes(document.activeElement.tagName)&&song){event.preventDefault();isPlaying?pausePlayback():startPlayback()}});
</script>
</body>
</html>"""


def download_verified(url, destination, expected_sha256=None):
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = destination.with_name(destination.name + ".part")
    digest = hashlib.sha256()
    request = urllib.request.Request(url, headers={"User-Agent": "Tabroom/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response, temporary_path.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
                if expected_sha256:
                    digest.update(chunk)
        if expected_sha256 and digest.hexdigest() != expected_sha256:
            raise ValueError(f"SHA-256 verification failed for {destination.name}")
        os.replace(temporary_path, destination)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def ensure_audio_assets():
    AUDIO_VENDOR_DIR.mkdir(parents=True, exist_ok=True)
    soundfont = AUDIO_VENDOR_DIR / "FluidR3Mono_GM2.SF2"
    needs_soundfont = not soundfont.exists()
    if not needs_soundfont:
        digest = hashlib.sha256()
        with soundfont.open("rb") as source:
            while chunk := source.read(1024 * 1024):
                digest.update(chunk)
        needs_soundfont = digest.hexdigest() != SOUNDFONT_SHA256
    if needs_soundfont:
        print("FluidR3 Mono音源（約119MB）をダウンロードしています...")
        download_verified(SOUNDFONT_URL, soundfont, SOUNDFONT_SHA256)

    required_files = {
        "package/externals/libfluidsynth-2.4.6.js": "libfluidsynth-2.4.6.js",
        "package/dist/js-synthesizer.min.js": "js-synthesizer.min.js",
    }
    if any(not (AUDIO_VENDOR_DIR / name).is_file() for name in required_files.values()):
        package_request = urllib.request.Request(
            SYNTHESIZER_PACKAGE_URL, headers={"User-Agent": "Tabroom/1.0"}
        )
        with urllib.request.urlopen(package_request, timeout=60) as response:
            package_data = response.read()
        with tarfile.open(fileobj=io.BytesIO(package_data), mode="r:gz") as package:
            for package_name, local_name in required_files.items():
                member = package.extractfile(package_name)
                if member is None:
                    raise ValueError(f"Missing {package_name} in js-synthesizer package")
                (AUDIO_VENDOR_DIR / local_name).write_bytes(member.read())


def pitch_name(pitch):
    return f"{PITCH_NAMES[pitch % 12]}{pitch // 12 - 1}"


def beat_duration(beat):
    duration = 4 / beat.duration.value
    if beat.duration.isDotted:
        duration *= 1.5
    tuplet = beat.duration.tuplet
    if tuplet.enters:
        duration *= tuplet.times / tuplet.enters
    return duration


def parse_legacy_song(path):
    song = guitarpro.parse(str(path))
    tracks = []
    max_beats = 0.0
    for track_index, track in enumerate(song.tracks):
        events = []
        measure_starts = []
        measure_start = 0.0
        for measure in track.measures:
            measure_starts.append(round(measure_start, 4))
            measure_beats = 0.0
            for voice in measure.voices:
                voice_start = 0.0
                for beat in voice.beats:
                    duration = beat_duration(beat)
                    for note in beat.notes:
                        pitch = note.realValue
                        events.append(
                            {
                                "start": round(measure_start + voice_start, 4),
                                "duration": round(duration * note.durationPercent, 4),
                                "string": note.string,
                                "fret": note.value,
                                "pitch": pitch,
                                "name": pitch_name(pitch),
                                "velocity": note.velocity,
                            }
                        )
                    voice_start += duration
                measure_beats = max(measure_beats, voice_start)
            measure_start += measure_beats
        max_beats = max(max_beats, measure_start)
        tuning = [string.value for string in sorted(track.strings, key=lambda item: item.number)]
        tracks.append(
            {
                "index": track_index,
                "name": track.name or f"Track {track_index + 1}",
                "program": int(track.channel.instrument),
                "percussion": bool(track.isPercussionTrack or track.channel.isPercussionChannel),
                "strings": len(tuning),
                "tuning": [pitch_name(value) for value in tuning],
                "measureStarts": measure_starts,
                "events": events,
            }
        )
    return {
        "title": song.title or "Untitled",
        "artist": song.artist or "",
        "tempo": int(song.tempo),
        "tracks": tracks,
        "durationBeats": round(max_beats, 4),
    }


def element_text(element, path, default=""):
    child = element.find(path)
    return child.text.strip() if child is not None and child.text else default


def parse_gpif(path):
    with zipfile.ZipFile(path) as archive:
        score_name = next(
            (name for name in archive.namelist() if name.lower().endswith("content/score.gpif")),
            None,
        )
        if score_name is None:
            raise ValueError("GPIF score is missing")
        info = archive.getinfo(score_name)
        if info.file_size > 64 * 1024 * 1024:
            raise ValueError("GPIF score is too large")
        root = ElementTree.fromstring(archive.read(score_name))

    score = root.find("Score")
    title = element_text(score, "Title", "Untitled") if score is not None else "Untitled"
    artist = element_text(score, "Artist") if score is not None else ""

    tempo = 120
    automations = root.findall("./MasterTrack/Automations/Automation")
    for automation in automations:
        if element_text(automation, "Type") != "Tempo":
            continue
        if element_text(automation, "Bar", "0") != "0":
            continue
        if float(element_text(automation, "Position", "0") or 0) != 0:
            continue
        value = element_text(automation, "Value").split()
        if value:
            bpm = float(value[0])
            unit = int(value[1]) if len(value) > 1 else 2
            quarter_factor = {1: 0.5, 2: 1, 3: 1.5, 4: 2, 5: 3}.get(unit, 1)
            tempo = max(1, round(bpm * quarter_factor))
        break

    tracks_parent = root.find("Tracks")
    master_track_ids = element_text(root, "./MasterTrack/Tracks").split()
    track_elements = {
        element.get("id"): element
        for element in (tracks_parent.findall("Track") if tracks_parent is not None else [])
    }
    if not master_track_ids:
        master_track_ids = list(track_elements)

    tracks = []
    staff_offsets = {}
    offset = 0
    for index, track_id in enumerate(master_track_ids):
        track_element = track_elements.get(track_id)
        if track_element is None:
            continue
        staff_elements = track_element.findall("./Staves/Staff")
        staff_offsets[track_id] = (offset, max(len(staff_elements), 1))
        offset += max(len(staff_elements), 1)
        tuning = []
        instrument_type = element_text(track_element, "./InstrumentSet/Type")
        percussion = instrument_type.lower() == "drumkit"
        program_text = element_text(track_element, "./Sounds/Sound/MIDI/Program")
        if not program_text:
            program_text = element_text(track_element, "./GeneralMidi/Program")
        if not program_text:
            program_text = {
                "nylonguitar": "24",
                "steelguitar": "25",
                "electricguitar": "27",
                "electricbass": "33",
                "acousticbass": "32",
            }.get(instrument_type.lower(), "0")
        program = int(program_text or 0)
        if staff_elements:
            for prop in staff_elements[0].findall("./Properties/Property"):
                if prop.get("name") == "Tuning":
                    pitches = element_text(prop, "Pitches")
                    if pitches:
                        tuning = [int(pitch) for pitch in pitches.split()]
                    break
        if not tuning or not any(tuning):
            tuning = [40, 45, 50, 55, 59, 64]
        tracks.append(
            {
                "id": track_id,
                "index": index,
                "name": element_text(track_element, "Name", f"Track {index + 1}"),
                "program": program,
                "percussion": percussion,
                "tuning_low_to_high": tuning,
                "events": [],
                "measureStarts": [],
            }
        )

    def indexed_elements(parent_name, element_name):
        parent = root.find(parent_name)
        if parent is None:
            return {}
        return {element.get("id"): element for element in parent.findall(element_name)}

    bars = indexed_elements("Bars", "Bar")
    voices = indexed_elements("Voices", "Voice")
    beats = indexed_elements("Beats", "Beat")
    notes = indexed_elements("Notes", "Note")
    rhythms = indexed_elements("Rhythms", "Rhythm")
    note_values = {
        "Long": 8,
        "DoubleWhole": 8,
        "Whole": 4,
        "Half": 2,
        "Quarter": 1,
        "Eighth": 0.5,
        "16th": 0.25,
        "32nd": 0.125,
        "64th": 0.0625,
        "128th": 0.03125,
        "256th": 0.015625,
    }
    master_bars = root.findall("./MasterBars/MasterBar")
    elapsed = 0.0
    for measure_index, master_bar in enumerate(master_bars):
        for track in tracks:
            track["measureStarts"].append(round(elapsed, 4))

        bar_ids = element_text(master_bar, "Bars").split()
        measure_duration = 0.0
        for track in tracks:
            staff_offset, _staff_count = staff_offsets[track["id"]]
            if staff_offset >= len(bar_ids):
                continue
            bar = bars.get(bar_ids[staff_offset])
            if bar is None:
                continue
            voice_durations = []
            voice_ids = element_text(bar, "Voices").split()
            for voice_id in voice_ids:
                voice = voices.get(voice_id)
                if voice is None:
                    continue
                position = 0.0
                for beat_id in element_text(voice, "Beats").split():
                    beat = beats.get(beat_id)
                    if beat is None:
                        continue
                    rhythm = rhythms.get(beat.find("Rhythm").get("ref")) if beat.find("Rhythm") is not None else None
                    duration = 1.0
                    if rhythm is not None:
                        value_name = element_text(rhythm, "NoteValue", "Quarter")
                        duration = note_values.get(value_name, 1.0)
                        dot = rhythm.find("AugmentationDot")
                        if dot is not None:
                            count = int(dot.get("count", "1"))
                            duration *= sum(0.5**index for index in range(count + 1))
                        tuplet = rhythm.find("PrimaryTuplet")
                        if tuplet is not None:
                            numerator = int(tuplet.get("num", "1"))
                            denominator = int(tuplet.get("den", "1"))
                            if numerator:
                                duration *= denominator / numerator

                    note_ids = element_text(beat, "Notes").split()
                    for note_id in note_ids:
                        note = notes.get(note_id)
                        if note is None:
                            continue
                        string_number = None
                        fret = None
                        for prop in note.findall("./Properties/Property"):
                            name = prop.get("name")
                            if name == "String":
                                string_number = int(element_text(prop, "String", "-1"))
                            elif name == "Fret":
                                fret = int(element_text(prop, "Fret", "0"))
                        tuning = track["tuning_low_to_high"]
                        if string_number is None or fret is None or not 0 <= string_number < len(tuning):
                            continue
                        pitch = tuning[string_number] + fret
                        track["events"].append(
                            {
                                "start": round(elapsed + position, 4),
                                "duration": round(duration, 4),
                                "string": len(tuning) - string_number,
                                "fret": fret,
                                "pitch": pitch,
                                "name": pitch_name(pitch),
                                "velocity": 90,
                            }
                        )
                    position += duration
                voice_durations.append(position)
            measure_duration = max(measure_duration, max(voice_durations, default=0.0))

        time_signature = element_text(master_bar, "Time", "4/4").split("/")
        if len(time_signature) == 2:
            numerator, denominator = (int(value) for value in time_signature)
            measure_duration = max(measure_duration, numerator * 4 / denominator)
        elapsed += measure_duration

    result_tracks = []
    for track in tracks:
        tuning = track.pop("tuning_low_to_high")
        result_tracks.append(
            {
                "index": track["index"],
                "name": track["name"],
                "program": track["program"],
                "percussion": track["percussion"],
                "strings": len(tuning),
                "tuning": [pitch_name(pitch) for pitch in reversed(tuning)],
                "measureStarts": track["measureStarts"],
                "events": track["events"],
            }
        )
    return {
        "title": title or "Untitled",
        "artist": artist,
        "tempo": tempo,
        "tracks": result_tracks,
        "durationBeats": round(elapsed, 4),
    }


def parse_song(path):
    if Path(path).suffix.lower() == ".gp" and zipfile.is_zipfile(path):
        return parse_gpif(path)
    return parse_legacy_song(path)


@app.get("/")
def index():
    return PAGE


@app.post("/api/upload")
def upload():
    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename:
        return jsonify(error="ファイルを選択してください。"), 400
    suffix = Path(secure_filename(uploaded.filename)).suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        return jsonify(error="対応形式は Guitar Pro 3〜5（.gp3 / .gp4 / .gp5）と Guitar Pro 7/8（.gp）です。"), 415

    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as temp_file:
            temp_path = temp_file.name
            uploaded.save(temp_path)
        data = parse_song(temp_path)
        if not data["tracks"]:
            return jsonify(error="このファイルにはトラックがありません。"), 422
        return jsonify(data)
    except (GPException, OSError, ValueError, EOFError, IndexError, struct.error, zipfile.BadZipFile, ElementTree.ParseError) as error:
        app.logger.info("Could not parse uploaded Guitar Pro file: %s", error)
        return jsonify(error="ファイルを読み込めませんでした。対応するGuitar Pro形式か、破損していないファイルか確認してください。"), 422
    finally:
        if temp_path and os.path.exists(temp_path):
            os.remove(temp_path)


@app.errorhandler(413)
def file_too_large(_error):
    return jsonify(error="ファイルサイズは20MB以下にしてください。"), 413


if __name__ == "__main__":
    ensure_audio_assets()
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
