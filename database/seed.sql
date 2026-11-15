-- These are invented records for an application demonstration, not real incidents.
-- generate_series makes the same 1,000 patterns on every fresh database.
WITH places(name, lat, lon) AS (
  VALUES ('Beirut',33.8938,35.5018),('Tripoli',34.4367,35.8497),
         ('Sidon',33.5630,35.3688),('Tyre',33.2705,35.2038),
         ('Jounieh',33.9808,35.6178),('Zahle',33.8463,35.9020),
         ('Baalbek',34.0060,36.2181),('Nabatieh',33.3789,35.4839)
), numbered AS (
  SELECT n, (ARRAY['fire','road_accident','flood','storm','industrial_accident','public_safety'])[(n % 6)+1] AS kind,
         (ARRAY['critical','high','medium','low','very_low'])[(n % 5)+1] AS threat,
         (ARRAY['en','ar','fr'])[(n % 3)+1] AS lang,
         (ARRAY['News Desk','Community Report','Municipal Update','Weather Bulletin'])[(n % 4)+1] AS origin,
         (ARRAY['Beirut','Tripoli','Sidon','Tyre','Jounieh','Zahle','Baalbek','Nabatieh'])[(n % 8)+1] AS place
  FROM generate_series(0,999) AS n
)
INSERT INTO unified_incidents_dataset
  (text,language,incident_category,incident_subcategory,threat_level,location_name,latitude,longitude,source,source_type,article_date)
SELECT CASE lang WHEN 'ar' THEN 'بيانات تجريبية اصطناعية: بلاغ ' || kind || ' في ' || place
                 WHEN 'fr' THEN 'DONNÉES SYNTHÉTIQUES DE DÉMONSTRATION : signalement ' || kind || ' à ' || place
                 ELSE 'SYNTHETIC DEMONSTRATION DATA: ' || kind || ' report in ' || place END,
       lang, kind, kind, threat, place, p.lat, p.lon, origin,
       CASE WHEN origin='Weather Bulletin' THEN 'Weather' ELSE 'News' END,
       CASE WHEN n<80 THEN NOW() - (n * INTERVAL '6 minutes')
            WHEN n<180 THEN NOW() - ((1+(n-80)%6) * INTERVAL '1 day') - (((n-80)%24) * INTERVAL '1 hour')
            WHEN n<600 THEN NOW() - ((n-170) * INTERVAL '1 day')
            ELSE NOW() - ((n-385) * INTERVAL '2 days') END
FROM numbered JOIN places p ON p.name=numbered.place
WHERE NOT EXISTS (SELECT 1 FROM unified_incidents_dataset);
