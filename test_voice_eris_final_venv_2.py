import asyncio
import os
import torch
import numpy as np
import scipy.io.wavfile
from transformers import VoiceboxModel, VoiceboxTokenizer

async def generate_speech_audio(text_prompt: str, output_path: str = "output.wav"):
    device = "cuda" if torch.cuda.is_available() else "cpu"
    
    tokenizer = VoiceboxTokenizer.from_pretrained("facebook/voicebox")
    model = VoiceboxModel.from_pretrained("facebook/voicebox").to(device)
    model.eval()

    inputs = tokenizer(text_prompt, return_tensors="pt").to(device)
    
    with torch.no_grad():
        audio_output = model.generate(
            input_ids=inputs["input_ids"],
            attention_mask=inputs["attention_mask"],
            max_new_tokens=1000
        )

    audio_data = audio_output.cpu().numpy().squeeze()
    
    if audio_data.ndim > 1:
        audio_data = audio_data[0]
        
    audio_data = (audio_data * 32767).astype(np.int16)
    
    scipy.io.wavfile.write(output_path, rate=16000, data=audio_data)
    print(f"Audio generado exitosamente en: {os.path.abspath(output_path)}")

if __name__ == "__main__":
    text = "Hello, this is a test of the Voicebox speech synthesis system running in a production environment."
    try:
        asyncio.run(generate_speech_audio(text))
    except Exception as e:
        print(f"Error durante la síntesis: {str(e)}")
