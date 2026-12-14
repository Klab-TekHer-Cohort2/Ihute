import { CircleMarker, MapContainer, TileLayer, Tooltip } from 'react-leaflet'
import { SECTOR_COORDS } from '@/lib/demo-data'
import { cn } from '@/lib/utils'
import type { SectorCluster } from '@/lib/clusters'
import type { FieldReport } from '@/types'

export function ReportsMap({
  clusters,
  reports,
  className,
  selected,
  onSelect,
}: {
  clusters: SectorCluster[]
  reports?: FieldReport[]
  className?: string
  selected?: string
  onSelect?: (sector: string) => void
}) {
  const locatedReports = reports?.filter((report) => report.location && report.status !== 'rejected')
  const firstLocation = locatedReports?.[0]?.location
  return (
    <div className={cn('relative isolate overflow-hidden rounded-2xl bg-brand-100', className)}>
      <MapContainer
        center={firstLocation ? [firstLocation.lat, firstLocation.lng] : [-1.94, 29.87]}
        zoom={firstLocation ? 11 : 8}
        scrollWheelZoom={false}
        className="size-full"
        attributionControl
      >
        <TileLayer
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>'
          url="https://{s}.basemaps.cartocdn.com/light_nolabels/{z}/{x}/{y}{r}.png"
          className="ihute-tiles"
        />
        {reports !== undefined
          ? locatedReports?.map((report) => report.location && (
              <CircleMarker
                key={report.id}
                center={[report.location.lat, report.location.lng]}
                radius={9}
                pathOptions={{
                  color: report.status === 'verified' ? '#e0a526' : '#f2c957',
                  weight: 2,
                  fillColor: report.status === 'verified' ? '#e0a526' : '#f8e0a0',
                  fillOpacity: 0.85,
                }}
                eventHandlers={{ click: () => onSelect?.(report.sector) }}
              >
                <Tooltip>
                  {report.farmerName} · {report.crop}
                </Tooltip>
              </CircleMarker>
            ))
          : clusters.map((c) => {
              const coordinates = SECTOR_COORDS[c.sector]
              if (!coordinates) return null
              const { lat, lng } = coordinates
              const active = selected === c.sector
              return (
                <CircleMarker
                  key={c.sector}
                  center={[lat, lng]}
                  radius={14 + c.count * 3}
                  pathOptions={{
                    color: active ? '#163f2d' : '#e0a526',
                    weight: active ? 3 : 2,
                    fillColor: c.verified > 0 ? '#f2c957' : '#f8e0a0',
                    fillOpacity: 0.85,
                  }}
                  eventHandlers={{ click: () => onSelect?.(c.sector) }}
                >
                  <Tooltip direction="center" permanent className="ihute-count">
                    <span className="block text-sm font-bold">{c.count}</span>
                    <span className="block text-[10px] font-medium">{c.sector}</span>
                  </Tooltip>
                </CircleMarker>
              )
            })}
      </MapContainer>
    </div>
  )
}
