# ── Prisma schema template ─────────────────────────────────────
PRISMA_BASE = '''generator client {{
  provider = "prisma-client-js"
}}

datasource db {{
  provider = "postgresql"
  url      = env("DATABASE_URL")
}}

{models}
'''

# One Prisma model block per DB table
PRISMA_MODEL_TEMPLATES = {
    "users": '''model User {{
  id        String   @id @default(cuid())
  email     String   @unique
  name      String?
  avatar    String?
  createdAt DateTime @default(now())
  updatedAt DateTime @updatedAt
  sessions  Session[]
  subscriptions Subscription[]
}}''',

    "sessions": '''model Session {{
  id        String   @id @default(cuid())
  userId    String
  token     String   @unique
  expiresAt DateTime
  createdAt DateTime @default(now())
  user      User     @relation(fields: [userId], references: [id])
}}''',

    "subscriptions": '''model Subscription {{
  id               String   @id @default(cuid())
  userId           String
  stripeCustomerId String   @unique
  stripePriceId    String
  status           String   @default("active")
  currentPeriodEnd DateTime
  createdAt        DateTime @default(now())
  user             User     @relation(fields: [userId], references: [id])
  invoices         Invoice[]
}}''',

    "invoices": '''model Invoice {{
  id             String       @id @default(cuid())
  subscriptionId String
  amount         Int
  status         String
  paidAt         DateTime?
  createdAt      DateTime     @default(now())
  subscription   Subscription @relation(fields: [subscriptionId], references: [id])
}}''',

    "classes": '''model Class {{
  id           String    @id @default(cuid())
  title        String
  instructor   String
  startTime    DateTime
  endTime      DateTime
  maxSlots     Int       @default(20)
  createdAt    DateTime  @default(now())
  bookings     Booking[]
}}''',

    "bookings": '''model Booking {{
  id        String   @id @default(cuid())
  userId    String
  classId   String
  bookedAt  DateTime @default(now())
  class     Class    @relation(fields: [classId], references: [id])
}}''',

    "products": '''model Product {{
  id          String   @id @default(cuid())
  name        String
  description String?
  price       Float
  stock       Int      @default(0)
  imageUrl    String?
  createdAt   DateTime @default(now())
  updatedAt   DateTime @updatedAt
}}''',

    "inventory_logs": '''model InventoryLog {{
  id        String   @id @default(cuid())
  productId String
  change    Int
  reason    String?
  createdAt DateTime @default(now())
}}''',

    "waivers": '''model Waiver {{
  id          String   @id @default(cuid())
  userId      String
  waiverType  String
  signedAt    DateTime @default(now())
  signatures  Signature[]
}}''',

    "signatures": '''model Signature {{
  id        String   @id @default(cuid())
  waiverId  String
  signedBy  String
  signedAt  DateTime @default(now())
  waiver    Waiver   @relation(fields: [waiverId], references: [id])
}}''',

    "appointments": '''model Appointment {{
  id            String   @id @default(cuid())
  userId        String
  serviceType   String
  scheduledAt   DateTime
  durationMins  Int      @default(60)
  status        String   @default("pending")
  createdAt     DateTime @default(now())
}}''',

    "availability": '''model Availability {{
  id          String   @id @default(cuid())
  date        DateTime
  startTime   DateTime
  endTime     DateTime
  isBooked    Boolean  @default(false)
  serviceType String
}}''',

    "email_logs": '''model EmailLog {{
  id        String   @id @default(cuid())
  userId    String
  subject   String
  status    String   @default("sent")
  sentAt    DateTime @default(now())
}}''',
}


# ── API route template ─────────────────────────────────────────
API_ROUTE_TEMPLATE = '''import {{ NextRequest, NextResponse }} from "next/server"

// {description}
// Plugin: {plugin}
// DB Table: {db_table}

export async function GET(req: NextRequest) {{
  try {{
    // TODO: Add your DB query here using Prisma
    // const data = await prisma.{db_table}.findMany()
    return NextResponse.json({{ success: true, data: [] }})
  }} catch (error) {{
    return NextResponse.json(
      {{ success: false, error: "Internal server error" }},
      {{ status: 500 }}
    )
  }}
}}

export async function POST(req: NextRequest) {{
  try {{
    const body = await req.json()
    // TODO: Validate with Zod and write to DB
    // const validated = schema.parse(body)
    // const result = await prisma.{db_table}.create({{ data: validated }})
    return NextResponse.json({{ success: true, data: body }})
  }} catch (error) {{
    return NextResponse.json(
      {{ success: false, error: "Internal server error" }},
      {{ status: 500 }}
    )
  }}
}}
'''


# ── React component template ───────────────────────────────────
COMPONENT_TEMPLATE = '''"use client"

import {{ useState, useEffect }} from "react"

// {description}
// Plugin: {plugin}
// API Route: {api_route}

interface {component}Props {{
  {props_interface}
}}

export default function {component}({{ {props_destructure} }}: {component}Props) {{
  const [data, setData]       = useState<any[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError]     = useState<string | null>(null)

  useEffect(() => {{
    async function fetchData() {{
      try {{
        const res = await fetch("{api_route}")
        const json = await res.json()
        if (json.success) setData(json.data)
        else setError(json.error)
      }} catch (err) {{
        setError("Failed to load data")
      }} finally {{
        setLoading(false)
      }}
    }}
    fetchData()
  }}, [])

  if (loading) return <div className="p-4 text-gray-500">Loading...</div>
  if (error)   return <div className="p-4 text-red-500">Error: {{error}}</div>

  return (
    <div className="p-4">
      <h2 className="text-xl font-semibold mb-4">{component}</h2>
      {{/* TODO: Build your UI here using the data array */}}
      <pre className="text-sm bg-gray-100 p-2 rounded">
        {{JSON.stringify(data, null, 2)}}
      </pre>
    </div>
  )
}}
'''


# ── env.example template ───────────────────────────────────────
ENV_EXAMPLE_TEMPLATE = '''# Auto-generated by LaunchPad AI
# Fill in all values before running the app

# Database
DATABASE_URL="postgresql://user:password@localhost:5432/{db_name}"

# {env_vars_commented}
'''