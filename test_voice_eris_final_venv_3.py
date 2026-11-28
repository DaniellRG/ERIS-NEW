import torch
import soundfile as sf
from audiocraft.models import Voicebox

def synthesize_audio(text, output_filename="output.wav"):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    # Carga del modelo preentrenado de Voicebox
    model = Voicebox.get_pretrained('facebook/voicebox').to(device)
    
    # Tokenización y preparación del prompt
    tokens = model.tokenize([text]).to(device)
    
    # Generación del audio (usando una duración estimada basada en caracteres)
    # Voicebox requiere especificaciones de longitud para la síntesis
    duration = len(text.split()) * 0.5 
    
    with torch.no_grad():
        wav = model.generate(tokens, duration=duration)
    
    # Normalización y guardado
    wav = wav.cpu().numpy().squeeze()
    sf.write(output_filename, wav, 16000)
    print(f"Audio guardado correctamente en: {output_filename}")

if __name__ == "__main__":
    text_to_speech = "Hello, this is a test of the voicebox synthesis system running in a virtual environment."
    synthesize_audio(text_to_speech)
