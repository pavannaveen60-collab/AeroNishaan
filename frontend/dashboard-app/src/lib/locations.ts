export type Area = { id: string; label: string; latitude: number; longitude: number };
export const CITIES: Area[] = [
  {id:"vadodara",label:"Vadodara",latitude:22.30,longitude:73.18},
  {id:"bengaluru",label:"Bengaluru",latitude:12.97,longitude:77.59},
  {id:"mangaluru",label:"Mangaluru",latitude:12.91,longitude:74.86},
  {id:"delhi",label:"Delhi NCR",latitude:28.61,longitude:77.21},
  {id:"tumakuru",label:"Tumakuru",latitude:13.34,longitude:77.10},
];
export const DEFAULT_AREA = CITIES[0];
export const approximate = (value: number) => Number(value.toFixed(2));
export function distanceKm(a: Pick<Area,"latitude"|"longitude">, b: Pick<Area,"latitude"|"longitude">) {
  const rad = Math.PI / 180;
  const dlat = (b.latitude-a.latitude)*rad;
  const dlon = (b.longitude-a.longitude)*rad;
  const h = Math.sin(dlat/2)**2 + Math.cos(a.latitude*rad)*Math.cos(b.latitude*rad)*Math.sin(dlon/2)**2;
  return 6371*2*Math.asin(Math.sqrt(Math.min(1,h)));
}
export function detectedArea(latitude:number, longitude:number): Area {
  const point = {latitude:approximate(latitude),longitude:approximate(longitude)};
  const closest = [...CITIES].sort((a,b)=>distanceKm(a,point)-distanceKm(b,point))[0];
  return {id:"current",label:distanceKm(closest,point)<=35 ? closest.label : "Current area",...point};
}
