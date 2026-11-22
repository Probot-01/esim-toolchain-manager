-- Pandoc filter for the design document PDF (tools/build_design_pdf.sh).
--
-- Tables: column widths in proportion to their content (damped), so a narrow
-- column of short words does not get as much room as a column of sentences;
-- the table spans the text width and its cells wrap.
-- Inline code: typeset with \path from the url package, so long paths and
-- commands can break at / . _ - instead of running into the margin.

-- characters of small text across the text width (A4, 2.5 cm margins)
local LINE = 80

function Table(tbl)
  local ncols = #tbl.colspecs
  local longest, word = {}, {}
  for i = 1, ncols do longest[i], word[i] = 4, 4 end
  local function measure(rows)
    for _, row in ipairs(rows) do
      for i, cell in ipairs(row.cells) do
        if i <= ncols then
          local s = pandoc.utils.stringify(cell.contents)
          longest[i] = math.max(longest[i], #s)
          for w in s:gmatch("%S+") do
            -- capitals and underscores are wider than an average letter
            local _, wide = w:gsub("[A-Z_]", "")
            word[i] = math.max(word[i], #w + 0.45 * wide)
          end
        end
      end
    end
  end
  measure(tbl.head.rows)
  for _, body in ipairs(tbl.bodies) do measure(body.body) end
  -- share by content (damped), but never narrower than the column's longest word
  -- (state names such as UNKNOWN_VERSION cannot break)
  local frac, fixed = {}, {}
  local function share()
    local free, total = 1, 0
    for i = 1, ncols do
      if fixed[i] then free = free - frac[i] else total = total + math.sqrt(math.min(longest[i], 400)) end
    end
    for i = 1, ncols do
      if not fixed[i] then frac[i] = free * math.sqrt(math.min(longest[i], 400)) / total end
    end
  end
  for _ = 1, ncols do
    share()
    local changed = false
    for i = 1, ncols do
      local need = math.min((word[i] + 4) / LINE, 0.45)
      if not fixed[i] and frac[i] < need then
        frac[i], fixed[i], changed = need, true, true
      end
    end
    if not changed then break end
  end
  for i = 1, ncols do
    tbl.colspecs[i] = {tbl.colspecs[i][1], frac[i]}
  end
  return tbl
end

local function delimiter(s)
  for _, d in ipairs({"|", "!", "+", "@", "=", "~", ";"}) do
    if not s:find(d, 1, true) then return d end
  end
  return nil
end

function Code(el)
  local s = el.text
  local d = delimiter(s)
  if d == nil or s:find("[%%#{}\\]") then
    return nil -- keep pandoc's own \texttt{} for the rare awkward one
  end
  -- \path drops spaces, so each word is its own \path, joined by ordinary spaces
  local parts = {}
  for word in s:gmatch("%S+") do
    table.insert(parts, "\\path" .. d .. word .. d)
  end
  return pandoc.RawInline("latex", table.concat(parts, "\\ "))
end

-- Table widths first (they measure the code text), then the code itself: in one
-- filter pandoc would rewrite the inline code before the tables are measured.
return {{Table = Table}, {Code = Code}}
