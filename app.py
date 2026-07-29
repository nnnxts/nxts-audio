import os
import subprocess
from flask import Flask, jsonify, render_template, request, send_file
import yt_dlp
import requests

app = Flask(__name__)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/analyze", methods=["POST"])
def analyze():
    data = request.get_json()
    url = data.get("url")

    if not url:
        return jsonify({"error": "Aucun lien fourni"}), 400

    ydl_opts = {
        "format": "bestaudio",
        "noplaylist": True,
        "cookiefile": "cookies.txt",
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)

            title = info.get("title", "Inconnu")
            uploader = info.get("uploader", info.get("artist", "Artiste inconnu"))
            thumbnail = info.get("thumbnail", "")
            stream_url = info.get("url", "")

            # Récupération de la date de sortie (format YYYYMMDD -> JJ/MM/AAAA)
            raw_date = info.get("upload_date", "")
            if raw_date and len(raw_date) == 8:
                release_date = f"{raw_date[6:8]}/{raw_date[4:6]}/{raw_date[0:4]}"
            else:
                release_date = "Inconnue"

            abr = info.get("abr")
            tbr = info.get("tbr")
            bitrate = int((abr or tbr or 128) * 1000)
            sample_rate = info.get("asr", 44100)
            codec = info.get("acodec", "unknown")

            isrc = info.get("isrc") or "Non disponible"

            original_filename = info.get("filepath") or info.get("alt_title") or info.get("track")
            if not original_filename:
                original_filename = "V4"
            if "/" in original_filename:
                original_filename = original_filename.split("/")[-1]

            query_str = f"{uploader} {title}"
            platforms = {
                "spotify": f"https://open.spotify.com/search/{query_str.replace(' ', '%20')}",
                "apple_music": f"https://music.apple.com/us/search?term={query_str.replace(' ', '%20')}",
                "youtube_music": f"https://music.youtube.com/search?q={query_str.replace(' ', '%20')}",
                "deezer": f"https://www.deezer.com/search/{query_str.replace(' ', '%20')}",
            }

            result = {
                "title": f"{uploader} - {title}",
                "artist": uploader,
                "track_title": title,
                "filename": original_filename,
                "bitrate": f"{bitrate} bps",
                "release_date": release_date,
                "sample_rate": f"{sample_rate} Hz",
                "codec": codec,
                "isrc": isrc,
                "thumbnail": thumbnail,
                "cover_url": thumbnail,
                "stream_url": stream_url,
                "url": url,
                "platforms": platforms,
            }
            return jsonify(result)

    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/download-audio", methods=["POST"])
def download_audio():
    data = request.get_json()
    url = data.get("url")
    if not url:
        return jsonify({"error": "Aucun lien fourni"}), 400

    os.makedirs("downloads", exist_ok=True)
    output_template = os.path.join("downloads", "temp_track.%(ext)s")

    target_url = url
    if "spotify.com" in url:
        try:
            with yt_dlp.YoutubeDL({"noplaylist": True, "cookiefile": "cookies.txt"}) as ydl:
                info_meta = ydl.extract_info(url, download=False)
                track_title = info_meta.get("title", "")
                track_artist = info_meta.get("uploader", info_meta.get("artist", ""))
                if track_title:
                    target_url = f"ytsearch1:{track_artist} {track_title}"
        except Exception:
            pass

    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": output_template,
        "noplaylist": True,
        "cookiefile": "cookies.txt",
        "postprocessors": [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3",
            "preferredquality": "320",
        }],
    }

    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target_url, download=True)
            if "entries" in info:
                info = info["entries"][0]

            title = info.get("title", "Inconnu")
            uploader = info.get("uploader", "Artiste inconnu")
            
            mp3_filename = os.path.join("downloads", "temp_track.mp3")
            safe_name = f"{uploader} - {title}".replace("/", "_").replace("\\", "_") + ".mp3"

        return send_file(mp3_filename, as_attachment=True, download_name=safe_name)
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/download-cover", methods=["POST"])
def download_cover():
    data = request.get_json()
    url = data.get("url")
    if not url:
        return jsonify({"error": "Aucun lien fourni"}), 400

    try:
        target_url = url
        if "spotify.com" in url:
            with yt_dlp.YoutubeDL({"noplaylist": True, "cookiefile": "cookies.txt"}) as ydl:
                info_meta = ydl.extract_info(url, download=False)
                track_title = info_meta.get("title", "")
                track_artist = info_meta.get("uploader", info_meta.get("artist", ""))
                if track_title:
                    target_url = f"ytsearch1:{track_artist} {track_title}"

        ydl_opts = {
            "noplaylist": True,
            "cookiefile": "cookies.txt",
        }
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(target_url, download=False)
            if "entries" in info:
                info = info["entries"][0]
            thumbnail_url = info.get("thumbnail")

        if not thumbnail_url:
            return jsonify({"error": "Aucune cover trouvée"}), 404

        response = requests.get(thumbnail_url)
        cover_path = os.path.join("downloads", "cover.jpg")
        os.makedirs("downloads", exist_ok=True)

        with open(cover_path, "wb") as f:
            f.write(response.content)

        return send_file(cover_path, as_attachment=True, download_name="cover.jpg")
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# --- ROUTE MISE À JOUR POUR NOMMER PROPREMENT LES STEMS ---
@app.route("/api/split-audio", methods=["POST"])
def split_audio():
    data = request.get_json()
    url = data.get("url")
    
    mp3_filename = os.path.join("downloads", "temp_track.mp3")
    if not os.path.exists(mp3_filename):
        return jsonify({"error": "Fichier introuvable. Téléchargez d'abord le morceau en MP3."}), 400

    try:
        target_url = url if url else ""
        if "spotify.com" in target_url:
            with yt_dlp.YoutubeDL({"noplaylist": True, "cookiefile": "cookies.txt"}) as ydl:
                info_meta = ydl.extract_info(target_url, download=False)
                track_title = info_meta.get("title", "")
                track_artist = info_meta.get("uploader", info_meta.get("artist", ""))
                if track_title:
                    target_url = f"ytsearch1:{track_artist} {track_title}"
        
        with yt_dlp.YoutubeDL({"noplaylist": True, "cookiefile": "cookies.txt"}) as ydl:
            info = ydl.extract_info(target_url, download=False)
            if "entries" in info:
                info = info["entries"][0]
            title = info.get("title", "track")
            uploader = info.get("uploader", "artiste")

        track_clean_name = f"{uploader} - {title}".replace("/", "_").replace("\\", "_").replace(":", "-").replace('"', "")

        output_dir = os.path.join("downloads", "separated")
        os.makedirs(output_dir, exist_ok=True)
        
        command = ["py", "-m", "demucs", "-n", "htdemucs", "-o", output_dir, mp3_filename]
        subprocess.run(command, check=True)

        src_folder = os.path.join(output_dir, "htdemucs", "temp_track")
        stems = ["vocals", "drums", "bass", "other"]
        pistes_urls = {}
        
        for stem in stems:
            src_file = os.path.join(src_folder, f"{stem}.wav")
            dest_filename = f"{track_clean_name} ({stem}).wav"
            dest_file = os.path.join(output_dir, dest_filename)
            
            if os.path.exists(src_file):
                os.replace(src_file, dest_file)
            
            pistes_urls[stem] = f"/download-stem/{dest_filename}"

        return jsonify({"success": True, "message": "Pistes séparées avec succès !", "pistes": pistes_urls})

    except Exception as e:
        return jsonify({"error": str(e)}), 500


# --- ROUTE ADAPTÉE POUR TÉLÉCHARGER LE STEM RENOMMÉ ---
@app.route("/download-stem/<filename>")
def download_stem(filename):
    try:
        stem_path = os.path.join("downloads", "separated", filename)
        if os.path.exists(stem_path):
            return send_file(stem_path, as_attachment=True)
        return "Piste introuvable", 404
    except Exception as e:
        return str(e), 500


if __name__ == "__main__":
    app.run(debug=True, port=5000)