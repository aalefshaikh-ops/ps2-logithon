"use client";
import {useEffect, useRef, useState} from "react";
import {Document, Page, pdfjs} from "react-pdf";
import type {Box, DocumentPage} from "@/lib/types";
import {ErrorState, Skeleton} from "@/components/ui";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

export default function PdfSource({url, pages, box}: {url:string; pages:DocumentPage[]; box:Box | null}) {
  const scroll = useRef<HTMLDivElement>(null);
  const layout = useRef<HTMLDivElement>(null);
  const highlight = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [rendered, setRendered] = useState(0);
  const [count, setCount] = useState(0);
  useEffect(() => {
    const element = layout.current;
    if (!element) return;
    const resize = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    resize.observe(element);
    return () => resize.disconnect();
  }, []);
  useEffect(() => {
    const container = scroll.current;
    const target = highlight.current;
    if (!container || !target || !box) return;
    const offset = target.getBoundingClientRect().top - container.getBoundingClientRect().top;
    container.scrollTo({top: container.scrollTop + offset - container.clientHeight / 3});
  }, [box, width, count, rendered]);

  const scale = box && box.page_w > 0 ? width / box.page_w : 0;
  return <div className="pdf-scroll" ref={scroll} aria-label="PDF source pages" tabIndex={0}>
    <div className="pdf-layout" ref={layout}>
      <Document file={url} loading={<Skeleton label="Loading PDF"/>} error={<ErrorState message="PDF could not be rendered."/>}
        onLoadSuccess={({numPages}) => setCount(numPages)}>
        {width > 0 && Array.from({length:count}, (_, index) => {
          const page = index + 1;
          const size = pages.find(p => p.page === page);
          return <div key={page} className="pdf-page" data-page={page}
            style={size ? {minHeight: width * size.height / size.width} : undefined}>
            <Page pageNumber={page} width={width} renderTextLayer={false} renderAnnotationLayer={false}
              onRenderSuccess={() => {if (page === box?.page) setRendered(page);}}/>
            {box?.page === page && scale > 0 && <div className="pdf-highlight" ref={highlight}
              aria-label={`Source highlight on page ${page}`} style={{left: box.x0 * scale, top: box.top * scale,
                width: (box.x1 - box.x0) * scale, height: (box.bottom - box.top) * scale}}/>}
          </div>;
        })}
      </Document>
    </div>
  </div>;
}
