import torch
import soundfile as sf
from audiocraft.models import Voicebox

def synthesize_audio(text, output_path="output.wav"):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    try:
        model = Voicebox.get_pretrained("facebook/voicebox")
        model.to(device)
        
        tokens = model.tokenize([text])
        duration = torch.tensor([2.0]).to(device)
        
        with torch.no_grad():
            wav = model.generate(
                tokens,
                duration,
                cfg_coef=2.5,
                top_k=250,
                top_p=0.95
            )
        
        wav = wav.squeeze().cpu().numpy()
        sf.write(output_path, wav, 16000)
        print(f"Audio guardado exitosamente en: {output_path}")
        
    except Exception as e:
        print(f"Error durante la síntesis: {str(e)}")

if __name__ == "__main__":
    test_text = "Hola, esta es una prueba de síntesis de voz utilizando el modelo Voicebox de Meta."
    synthesize_audio(test_text)
