import torch
import numpy as np
import soundfile as sf
from transformers import VoiceboxForConditionalGeneration, AutoTokenizer

def synthesize_audio(text, output_filename="output.wav"):
    model_id = "facebook/voicebox-base-en"
    
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    tokenizer = AutoTokenizer.from_pretrained(model_id)
    model = VoiceboxForConditionalGeneration.from_pretrained(model_id).to(device)
    
    inputs = tokenizer(text, return_tensors="pt").to(device)
    
    with torch.no_grad():
        output = model.generate(**inputs)
    
    audio_data = output.cpu().numpy().squeeze()
    
    sample_rate = 16000
    sf.write(output_filename, audio_data, sample_rate)
    print(f"Audio guardado exitosamente en: {output_filename}")

if __name__ == "__main__":
    text_input = "Hello, this is a test of the Voicebox speech synthesis model implemented in Python."
    try:
        synthesize_audio(text_input)
    except Exception as e:
        print(f"Error durante la síntesis: {e}")
