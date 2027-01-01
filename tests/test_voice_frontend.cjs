const test=require('node:test');
const assert=require('node:assert/strict');
test('audio encoder preserves original sample rate, PCM size and clipping',async()=>{
  const {encodeWav,wavRate}=await import('../custom_components/valetudo_local/frontend/voice-manager.js');
  const buf=encodeWav(new Float32Array([-1,0,1,2]),22050),v=new DataView(buf);
  assert.equal(wavRate(buf),22050);assert.equal(v.getUint16(22,true),1);assert.equal(v.getUint16(34,true),16);
  assert.equal(v.getInt16(44,true),-32768);assert.equal(v.getInt16(48,true),32767);assert.equal(v.getInt16(50,true),32767);
  assert.throws(()=>encodeWav(new Float32Array(16000*31),16000));assert.throws(()=>wavRate(new ArrayBuffer(16)));
});
