import {it,expect} from 'vitest'
import {amount,paise,money,remaining} from './money'
import {frames} from '../api/stream'
it('formats exact Indian amounts and the strict one-paise boundary',()=>{
 expect(money('123456.01')).toBe('₹1,23,456.01')
 expect(remaining('272','300',true)).toBe('₹27.99 available')
 expect(remaining('544','300',true)).toBe('Reduce by ₹244.01')
 expect(remaining('300','300',false)).toBe('₹0 available')
 expect(amount('0')).toBe(0)
 expect(paise('2000.01')).toBe(200001n)
 expect(paise('2000')).toBe(200000n)
 expect(paise('1999.99')).toBe(199999n)
})
it.each(['1.001','-1','1e4','92233720368547758.07','NaN'])('rejects lossy or malformed input %s',v=>expect(()=>amount(v)).toThrow())
it('decodes split UTF-8, CRLF frames, keepalives and adjacent events',async()=>{
 const bytes=new TextEncoder().encode(': online\r\n\r\ndata: {"type":"message_delta","text":"₹300"}\r\n\r\ndata: {"type":"progress","message":"ok"}\n\n')
 const values:unknown[]=[]
 const stream=new ReadableStream({start(c){for(const b of bytes)c.enqueue(Uint8Array.of(b));c.close()}})
 await frames(new Response(stream,{headers:{'content-type':'text/event-stream'}}),e=>values.push(e))
 expect(values).toEqual([{type:'message_delta',text:'₹300'},{type:'progress',message:'ok'}])
})
