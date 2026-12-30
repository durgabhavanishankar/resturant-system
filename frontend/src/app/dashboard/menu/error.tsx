'use client';
export default function ErrorPage({reset}:{error:Error;reset:()=>void}){return <section role="alert"><p>Unable to display menu management.</p><button onClick={reset}>Retry</button></section>;}
