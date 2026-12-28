// rc.5 strict direct RPC descriptors, shared by the host and web factory.
// The Python boundary checks the complete inner JSON contracts.
const pkg = "@local/quantpact-daily";
const serviceKey = "quantpactDaily";
function codec(typeSymbol: string, limit: number) {
  function parse(value: unknown) {
    if (typeof value !== "string" || value.length > limit) throw Error("无效请求");
    return value;
  }
  function safeParse(value: unknown) {
    try { return {success:true, data:parse(value)}; }
    catch (error) { return {success:false,error}; }
  }
  return {mode:"strict", typeSymbol, create:()=>({parse, safeParse}), jsonSchema:{type:"string", maxLength:limit}};
}
const descriptors = ["preview", "settings"].map(method => {
  const id = pkg + "#" + serviceKey + "/" + method;
  return {id, service:serviceKey, namespace:serviceKey, method, invocation:{kind:"direct"},
    parameters:[{name:"input", wire:"input", source:"json", codec:codec(id+":input", method==="preview"?160:65536)}],
    result:codec(id+":result", 8388608)};
});
export const TYPERT = {package:pkg, face:"host", schemas:[], invocations:descriptors,
  model:{services:[], events:[], objects:[]}};
