import os
import torch
import soundfile as sf
from audiocraft.models import Voicebox

os.environ["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"

def synthesize_speech(text, output_filename="output.wav"):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    model = Voicebox.get_pretrained("facebook/voicebox")
    model.to(device)
    model.eval()

    tokens = model.tokenize(text).to(device)
    
    with torch.no_grad():
        wav = model.generate(tokens)
    
    wav_cpu = wav.squeeze().cpu().numpy()
    
    sf.write(output_filename, wav_cpu, 16000)
    print(f"Archivo guardado exitosamente en: {output_filename}")

if __name__ == "__main__":
    prompt_text = "Hola, esta es una prueba de síntesis de voz utilizando Voicebox en entorno local."
    synthesize_speech(prompt_text)
