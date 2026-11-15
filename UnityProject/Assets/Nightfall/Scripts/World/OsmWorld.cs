using System;
using System.Collections.Generic;
using UnityEngine;
using Nightfall.Core;

namespace Nightfall.World
{
    // Formats produits par tools/osm_to_unity.py (JSON plat compatible JsonUtility).
    [Serializable] public class OsmBuildingJson { public long osm_id; public string kind; public string name; public int levels; public float height_m; public bool height_estimated; public float[] pts; }
    [Serializable] public class OsmRoadJson { public long osm_id; public string highway; public string name; public float width; public float[] pts; }
    [Serializable] public class OsmPlaceJson { public long osm_id; public string osm_type; public string key; public string kind; public string category; public string name; public float x; public float z; }
    [Serializable] public class OsmMapJson
    {
        public int schema_version; public string source; public string attribution; public string license;
        public float siporex_x, siporex_z, ficgayo_x, ficgayo_z;
        public OsmBuildingJson[] buildings; public OsmRoadJson[] roads; public OsmPlaceJson[] places;
    }

    /// <summary>Catégories de lieux exploitées (tools/osm_to_unity.py : champ "category").</summary>
    public enum PoiCategory { Other = 0, School = 1, Pharmacy = 2, Shop = 3, Fuel = 4, Restaurant = 5, Transport = 6 }

    /// <summary>Lieu OSM (école, pharmacie, commerce...). osm_id n'est unique que par osm_type ("node" ou "way").</summary>
    public struct Poi
    {
        public long OsmId; public string OsmType; public string Name; public string Kind;
        public PoiCategory Category; public Vector3 Position;
    }

    /// <summary>
    /// Monde construit à partir de données OpenStreetMap réelles (Siporex - Ficgayo, Yopougon), si le fichier
    /// Resources/Data/yopougon_unity.json est présent ET valide. Sinon <see cref="Create"/> renvoie null
    /// (avec <see cref="LastError"/> renseigné) et la mission 1 utilise le décor procédural CityGenerator.
    /// Ce code n'a PAS été compilé ni exécuté dans Unity. Les hauteurs absentes d'OSM sont estimées (non mesurées).
    /// </summary>
    public class OsmWorld : MonoBehaviour
    {
        public const string ResourceName = "Data/yopougon_unity";
        public const string DefaultAttribution = "\u00a9 OpenStreetMap contributors";
        // Seuils de validité (heuristiques) : en dessous, on préfère le repli CityGenerator.
        public const int MinBuildings = 50, MinRoads = 5, MinSpawnPoints = 8;
        const float MaxAbsCoord = 10000f;
        // Bornes de validation (miroir de tools/validate_yopougon_unity.py, vérifié par test_csharp_contract.py).
        public const float MaxHeight = 300f, MinRoadWidth = 0.5f, MaxRoadWidth = 60f;
        public const int MaxLevels = 60;
        public const int MaxPois = 1000;                    // plafond de lieux conservés dans la zone jouable
        public const float MaxRelocate = 150f;              // distance max pour sortir un repère d'un bâtiment
        public const int RelocateCandidates = 24;
        const int PoiCategoryCount = 7;
        /// <summary>Marqueurs visibles des lieux (un seul maillage par catégorie). Mettre à false avant Create pour les masquer ;
        /// la liste <see cref="Pois"/> reste interrogeable.</summary>
        public static bool ShowPoiMarkers = true;

        /// <summary>True si le fichier de données est présent (ne garantit PAS qu'il soit valide : voir Create).</summary>
        public static bool Available { get { return Resources.Load<TextAsset>(ResourceName) != null; } }
        /// <summary>Dernière raison d'échec de Create (null si succès ou jamais appelé).</summary>
        public static string LastError { get; private set; }
        public bool ShowAttribution = true;

        public float MinX, MaxX, MinZ, MaxZ;
        public Vector3 PlayerStart, Siporex, Ficgayo;
        public string Attribution = "";
        public int BuildingCount, RoadCount;
        /// <summary>Repères tels que dans le JSON ; Siporex/Ficgayo/PlayerStart sont déplacés sur la route la plus proche
        /// quand le repère brut tombe dans l'empreinte d'un bâtiment OSM (spawn dans un mur sinon).</summary>
        public Vector3 SiporexLandmark, FicgayoLandmark;
        public bool SiporexRelocated, FicgayoRelocated;
        public readonly List<Poi> Pois = new List<Poi>();
        public readonly int[] PoiCountByCategory = new int[PoiCategoryCount];
        public bool PoisTruncated;
        readonly List<Mesh> ownedMeshes = new List<Mesh>();
        public readonly List<Vector3> SpawnPoints = new List<Vector3>();
        public readonly List<Collider> CoverColliders = new List<Collider>();
        public Transform Target;

        class Chunk { public GameObject Go; public Vector3 Center; }
        readonly List<Chunk> chunks = new List<Chunk>();
        float timer;

        /// <summary>Charge, valide puis construit la carte. Retourne null (sans exception) si impossible : le
        /// appelant doit alors utiliser CityGenerator.</summary>
        public static OsmWorld Create(Transform parent)
        {
            LastError = null;
            OsmMapJson map;
            string error;
            if (!TryLoadMap(out map, out error))
            {
                LastError = error;
                Debug.LogWarning("[OsmWorld] Carte OSM inutilisable, repli sur CityGenerator : " + error);
                return null;
            }
            var go = new GameObject("MondeOSM");
            OsmWorld w = null;
            try
            {
                go.transform.SetParent(parent, false);
                w = go.AddComponent<OsmWorld>();
                w.Build(map);
                if (w.BuildingCount < MinBuildings) throw new InvalidOperationException("seulement " + w.BuildingCount + " bâtiments dans la zone jouable");
                if (w.RoadCount < MinRoads) throw new InvalidOperationException("seulement " + w.RoadCount + " routes dans la zone jouable");
                if (w.SpawnPoints.Count < MinSpawnPoints) throw new InvalidOperationException("seulement " + w.SpawnPoints.Count + " points d'apparition");
                return w;
            }
            catch (Exception ex)
            {
                LastError = ex.Message;
                Debug.LogWarning("[OsmWorld] Construction échouée, repli sur CityGenerator : " + ex.Message);
                go.SetActive(false);                    // retire immédiatement les colliders partiels du moteur physique
                if (w != null) w.DestroyOwnedMeshes();
                UnityEngine.Object.Destroy(go);
                return null;
            }
        }

        /// <summary>Lit et valide le JSON. Ne lève jamais d'exception.</summary>
        public static bool TryLoadMap(out OsmMapJson map, out string error)
        {
            map = null; error = null;
            TextAsset ta = Resources.Load<TextAsset>(ResourceName);
            if (ta == null) { error = "fichier Resources/" + ResourceName + ".json absent"; return false; }
            try { map = JsonUtility.FromJson<OsmMapJson>(ta.text); }
            catch (Exception ex) { error = "JSON illisible : " + ex.Message; map = null; return false; }
            finally { Resources.UnloadAsset(ta); }       // libère le texte brut (~1 Mo, copie UTF-16 ~2 Mo) : gain mémoire non mesuré
            return Validate(map, out error);
        }

        /// <summary>Contrôle de schéma et de valeurs (miroir de tools/validate_yopougon_unity.py). Une donnée invalide
        /// fait refuser TOUTE la carte : aucune géométrie n'est construite à partir de valeurs douteuses.</summary>
        public static bool Validate(OsmMapJson map, out string error)
        {
            error = null;
            if (map == null) { error = "JSON vide"; return false; }
            if (map.schema_version != 1) { error = "schema_version " + map.schema_version + " non supporté (1 attendu)"; return false; }
            if (map.buildings == null || map.roads == null) { error = "tableaux buildings/roads absents"; return false; }
            if (map.buildings.Length < MinBuildings) { error = "trop peu de bâtiments (" + map.buildings.Length + ")"; return false; }
            if (map.roads.Length < MinRoads) { error = "trop peu de routes (" + map.roads.Length + ")"; return false; }
            if (!Finite(map.siporex_x) || !Finite(map.siporex_z) || !Finite(map.ficgayo_x) || !Finite(map.ficgayo_z)) { error = "repères Siporex/Ficgayo non finis"; return false; }
            if (Mathf.Abs(map.siporex_x) > MaxAbsCoord || Mathf.Abs(map.siporex_z) > MaxAbsCoord || Mathf.Abs(map.ficgayo_x) > MaxAbsCoord || Mathf.Abs(map.ficgayo_z) > MaxAbsCoord) { error = "repères hors limites"; return false; }
            float dx = map.siporex_x - map.ficgayo_x, dz = map.siporex_z - map.ficgayo_z;
            if (dx * dx + dz * dz < 50f * 50f) { error = "repères Siporex et Ficgayo confondus"; return false; }
            for (int i = 0; i < map.buildings.Length; i++)
            {
                var b = map.buildings[i];
                if (b == null) { error = "bâtiment #" + i + " nul"; return false; }
                if (!ValidPts(b.pts, 6)) { error = "bâtiment #" + i + " : points invalides"; return false; }
                if (b.levels < 0 || b.levels > MaxLevels) { error = "bâtiment #" + i + " : levels hors 0.." + MaxLevels; return false; }
                if (!Finite(b.height_m) || b.height_m < 0f || b.height_m > MaxHeight) { error = "bâtiment #" + i + " : height_m invalide"; return false; }
            }
            for (int i = 0; i < map.roads.Length; i++)
            {
                var r = map.roads[i];
                if (r == null) { error = "route #" + i + " nulle"; return false; }
                if (!ValidPts(r.pts, 4)) { error = "route #" + i + " : points invalides"; return false; }
                if (!Finite(r.width) || r.width < MinRoadWidth || r.width > MaxRoadWidth) { error = "route #" + i + " : width invalide"; return false; }
            }
            if (map.places != null)   // tableau optionnel : absent = aucun lieu
            {
                for (int i = 0; i < map.places.Length; i++)
                {
                    var p = map.places[i];
                    if (p == null) { error = "lieu #" + i + " nul"; return false; }
                    if (!Finite(p.x) || !Finite(p.z) || Mathf.Abs(p.x) > MaxAbsCoord || Mathf.Abs(p.z) > MaxAbsCoord) { error = "lieu #" + i + " : position invalide"; return false; }
                }
            }
            return true;
        }

        static bool Finite(float v) { return !float.IsNaN(v) && !float.IsInfinity(v); }

        static bool ValidPts(float[] pts, int minCount)
        {
            if (pts == null || pts.Length < minCount || (pts.Length & 1) != 0) return false;
            for (int i = 0; i < pts.Length; i++) if (!Finite(pts[i]) || Mathf.Abs(pts[i]) > MaxAbsCoord) return false;
            return true;
        }

        /// <summary>Refuse tout maillage vide, non fini ou à indices hors limites (déclenche le repli CityGenerator).</summary>
        static void RequireSaneMesh(string name, List<Vector3> v, List<int> t)
        {
            if (v.Count == 0 || t.Count == 0 || t.Count % 3 != 0) throw new InvalidOperationException("maillage " + name + " vide ou incohérent");
            for (int i = 0; i < v.Count; i++)
            {
                Vector3 p = v[i];
                if (!Finite(p.x) || !Finite(p.y) || !Finite(p.z)) throw new InvalidOperationException("maillage " + name + " : sommet non fini");
            }
            for (int i = 0; i < t.Count; i++)
                if (t[i] < 0 || t[i] >= v.Count) throw new InvalidOperationException("maillage " + name + " : indice hors limites");
        }

        Mesh Own(Mesh m) { ownedMeshes.Add(m); return m; }

        void DestroyOwnedMeshes()
        {
            for (int i = 0; i < ownedMeshes.Count; i++) if (ownedMeshes[i] != null) UnityEngine.Object.Destroy(ownedMeshes[i]);
            ownedMeshes.Clear();
        }

        void OnDestroy() { DestroyOwnedMeshes(); }   // les Mesh créés par code ne sont pas libérés avec leur GameObject

        // ---------------------------------------------------------------- Construction
        void Build(OsmMapJson map)
        {
            Attribution = (string.IsNullOrEmpty(map.attribution) || map.attribution.IndexOf("OpenStreetMap", StringComparison.OrdinalIgnoreCase) < 0) ? DefaultAttribution : map.attribution;
            SiporexLandmark = new Vector3(map.siporex_x, 0.2f, map.siporex_z);
            FicgayoLandmark = new Vector3(map.ficgayo_x, 0.2f, map.ficgayo_z);
            const float pad = 200f;
            // La zone jouable est définie par les repères BRUTS (identique à tools/validate_yopougon_unity.py).
            MinX = Mathf.Min(SiporexLandmark.x, FicgayoLandmark.x) - pad; MaxX = Mathf.Max(SiporexLandmark.x, FicgayoLandmark.x) + pad;
            MinZ = Mathf.Min(SiporexLandmark.z, FicgayoLandmark.z) - pad; MaxZ = Mathf.Max(SiporexLandmark.z, FicgayoLandmark.z) + pad;
            float rx, rz; bool moved;
            if (!RelocateToRoad(map.siporex_x, map.siporex_z, map, out rx, out rz, out moved))
                throw new InvalidOperationException("repère Siporex dans un bâtiment et aucune route dégagée à moins de " + MaxRelocate + " m");
            Siporex = new Vector3(rx, 0.2f, rz); SiporexRelocated = moved;
            if (!RelocateToRoad(map.ficgayo_x, map.ficgayo_z, map, out rx, out rz, out moved))
                throw new InvalidOperationException("repère Ficgayo dans un bâtiment et aucune route dégagée à moins de " + MaxRelocate + " m");
            Ficgayo = new Vector3(rx, 0.2f, rz); FicgayoRelocated = moved;
            PlayerStart = Siporex;

            bool low = QualityProfile.UseLowProfile;

            // Sol et murs invisibles aux limites de la zone jouable.
            var ground = GameObject.CreatePrimitive(PrimitiveType.Cube);
            ground.name = "Sol";
            ground.transform.SetParent(transform, false);
            ground.transform.position = new Vector3((MinX + MaxX) * 0.5f, -0.3f, (MinZ + MaxZ) * 0.5f);
            ground.transform.localScale = new Vector3(MaxX - MinX, 0.6f, MaxZ - MinZ);
            ground.GetComponent<Renderer>().sharedMaterial = Mats.Lit(new Color(0.07f, 0.065f, 0.055f), 0f, 0.05f);
            AddWall(new Vector3(MinX - 1f, 10f, (MinZ + MaxZ) * 0.5f), new Vector3(2f, 20f, MaxZ - MinZ + 4f));
            AddWall(new Vector3(MaxX + 1f, 10f, (MinZ + MaxZ) * 0.5f), new Vector3(2f, 20f, MaxZ - MinZ + 4f));
            AddWall(new Vector3((MinX + MaxX) * 0.5f, 10f, MinZ - 1f), new Vector3(MaxX - MinX + 4f, 20f, 2f));
            AddWall(new Vector3((MinX + MaxX) * 0.5f, 10f, MaxZ + 1f), new Vector3(MaxX - MinX + 4f, 20f, 2f));

            BuildRoads(map.roads);
            BuildBuildings(map.buildings);
            BuildPlaces(map.places);
            // Les colliders créés dans cette frame doivent être visibles de NavGrid.BuildFromPhysics (appelé juste après).
            Physics.SyncTransforms();
        }

        void AddWall(Vector3 pos, Vector3 size)
        {
            var go = new GameObject("Limite");
            go.transform.SetParent(transform, false);
            go.transform.position = pos;
            go.AddComponent<BoxCollider>().size = size;
        }

        bool Inside(float x, float z) { return x >= MinX && x <= MaxX && z >= MinZ && z <= MaxZ; }

        // ---------------------------------------------------------------- Routes
        void BuildRoads(OsmRoadJson[] roads)
        {
            if (roads == null) return;
            var verts = new List<Vector3>();
            var tris = new List<int>();
            float sinceSpawn = 0f;
            for (int r = 0; r < roads.Length; r++)
            {
                var rd = roads[r];
                if (rd.pts == null || rd.pts.Length < 4) continue;
                int n = rd.pts.Length / 2;
                bool any = false;
                for (int i = 0; i < n; i++) if (Inside(rd.pts[2 * i], rd.pts[2 * i + 1])) { any = true; break; }
                if (!any) continue;
                RoadCount++;
                float half = Mathf.Max(1f, Finite(rd.width) ? Mathf.Clamp(rd.width, MinRoadWidth, MaxRoadWidth) : MinRoadWidth) * 0.5f;
                for (int i = 0; i < n - 1; i++)
                {
                    Vector3 a = new Vector3(rd.pts[2 * i], 0.03f, rd.pts[2 * i + 1]);
                    Vector3 b = new Vector3(rd.pts[2 * i + 2], 0.03f, rd.pts[2 * i + 3]);
                    Vector3 d = b - a; d.y = 0f;
                    float len = d.magnitude;
                    if (!(len >= 0.05f)) continue;     // rejette aussi NaN
                    d /= len;
                    Vector3 side = new Vector3(-d.z, 0f, d.x) * half;
                    int v = verts.Count;
                    verts.Add(a - side); verts.Add(a + side); verts.Add(b + side); verts.Add(b - side);
                    // Vue du dessus, sens horaire (face visible vers le haut).
                    tris.Add(v); tris.Add(v + 1); tris.Add(v + 2);
                    tris.Add(v); tris.Add(v + 2); tris.Add(v + 3);

                    sinceSpawn += len;
                    if (sinceSpawn > 45f && Inside(b.x, b.z) && (b - Siporex).sqrMagnitude > 60f * 60f)
                    {
                        SpawnPoints.Add(new Vector3(b.x, 0.2f, b.z));
                        sinceSpawn = 0f;
                    }
                }
            }
            if (verts.Count == 0) return;
            RequireSaneMesh("Routes", verts, tris);
            var mesh = Own(new Mesh { name = "Routes", indexFormat = UnityEngine.Rendering.IndexFormat.UInt32 });
            mesh.SetVertices(verts); mesh.SetTriangles(tris, 0);
            mesh.RecalculateNormals(); mesh.RecalculateBounds();
            var go = new GameObject("Routes");
            go.transform.SetParent(transform, false);
            go.AddComponent<MeshFilter>().sharedMesh = mesh;
            var mr = go.AddComponent<MeshRenderer>();
            var m = Mats.Lit(new Color(0.045f, 0.045f, 0.05f), 0f, 0.3f);
            TryDoubleSided(m);
            mr.sharedMaterial = m;
            mr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
        }

        static void TryDoubleSided(Material m) { if (m != null && m.HasProperty("_Cull")) m.SetFloat("_Cull", 0f); }

        // ---------------------------------------------------------------- Bâtiments
        public class MeshAcc { public List<Vector3> V = new List<Vector3>(); public List<int> T = new List<int>(); public Vector3 Sum; public int N; }

        void BuildBuildings(OsmBuildingJson[] buildings)
        {
            if (buildings == null) return;
            Color[] palette =
            {
                new Color(0.16f, 0.15f, 0.13f), new Color(0.2f, 0.17f, 0.12f),
                new Color(0.12f, 0.13f, 0.15f), new Color(0.18f, 0.12f, 0.1f)
            };
            var accs = new Dictionary<long, MeshAcc>();
            const float cellSize = 120f;
            for (int i = 0; i < buildings.Length; i++)
            {
                var b = buildings[i];
                if (b.pts == null || b.pts.Length < 6) continue;
                int n = b.pts.Length / 2;
                bool any = false;
                float cx = 0f, cz = 0f;
                var poly = new List<Vector2>(n);
                for (int k = 0; k < n; k++)
                {
                    float x = b.pts[2 * k], z = b.pts[2 * k + 1];
                    if (Inside(x, z)) any = true;
                    poly.Add(new Vector2(x, z)); cx += x; cz += z;
                }
                if (!any) continue;
                cx /= n; cz /= n;

                // Hauteur : height_m > levels > estimation déterministe (non mesurée).
                float h = b.height_m > 0f ? b.height_m : (b.levels > 0 ? b.levels * 3.2f + 0.8f : 5f + (float)(Math.Abs(b.osm_id) % 5L));
                if (!Finite(h) || h <= 0f) continue;
                if (h > MaxHeight) h = MaxHeight;
                int color = (int)(Math.Abs(b.osm_id) % palette.Length);
                long key = ((long)(Mathf.FloorToInt((cx - MinX) / cellSize) + 100) * 1000L + (long)(Mathf.FloorToInt((cz - MinZ) / cellSize) + 100)) * 10L + color;
                MeshAcc acc;
                if (!accs.TryGetValue(key, out acc)) { acc = new MeshAcc(); accs[key] = acc; }
                if (AddBuilding(acc, poly, h)) { acc.Sum += new Vector3(cx, 0f, cz); acc.N++; BuildingCount++; }
            }

            foreach (var kv in accs)
            {
                MeshAcc acc = kv.Value;
                if (acc.V.Count == 0) continue;
                int color = (int)(kv.Key % 10L);
                RequireSaneMesh("Batiments_" + kv.Key, acc.V, acc.T);
                var mesh = Own(new Mesh { name = "Batiments", indexFormat = UnityEngine.Rendering.IndexFormat.UInt32 });
                mesh.SetVertices(acc.V); mesh.SetTriangles(acc.T, 0);
                mesh.RecalculateNormals(); mesh.RecalculateBounds();
                var go = new GameObject("Batiments_" + kv.Key);
                go.transform.SetParent(transform, false);
                go.AddComponent<MeshFilter>().sharedMesh = mesh;
                var mr = go.AddComponent<MeshRenderer>();
                var mat = Mats.Lit(palette[color], 0f, 0.12f);
                TryDoubleSided(mat);   // sécurité contre une erreur d'orientation des faces (non vérifiée sur appareil)
                mr.sharedMaterial = mat;
                go.AddComponent<MeshCollider>().sharedMesh = mesh;
                chunks.Add(new Chunk { Go = go, Center = acc.Sum / Mathf.Max(1, acc.N) });
            }
        }

        static float SignedArea(List<Vector2> p)
        {
            float a = 0f;
            for (int i = 0; i < p.Count; i++) { Vector2 u = p[i], v = p[(i + 1) % p.Count]; a += u.x * v.y - v.x * u.y; }
            return a * 0.5f;
        }

        /// <summary>Extrude l'empreinte : murs + toit (triangulation par oreilles). Retourne false si l'empreinte est dégénérée.</summary>
        public static bool AddBuilding(MeshAcc acc, List<Vector2> poly, float height)
        {
            if (poly.Count < 3 || !(height > 0f) || float.IsInfinity(height)) return false;   // !(h>0) rejette NaN
            // Retire un éventuel sommet de fermeture dupliqué.
            if ((poly[0] - poly[poly.Count - 1]).sqrMagnitude < 1e-6f) poly.RemoveAt(poly.Count - 1);
            if (poly.Count < 3) return false;
            float area = SignedArea(poly);
            if (!(Mathf.Abs(area) >= 1f)) return false;                  // rejette aussi NaN
            for (int i = 0; i < poly.Count; i++) if (!Finite(poly[i].x) || !Finite(poly[i].y)) return false;
            if (area > 0f) poly.Reverse();   // on travaille en sens horaire (z vers le haut de l'écran)

            int n = poly.Count;
            int baseIdx = acc.V.Count;
            // Murs : pour chaque arête a->b d'un polygone horaire, quad (aB, bB, bT) + (aB, bT, aT) visible de l'extérieur.
            for (int i = 0; i < n; i++)
            {
                Vector2 a = poly[i], b = poly[(i + 1) % n];
                int v = acc.V.Count;
                acc.V.Add(new Vector3(a.x, 0f, a.y)); acc.V.Add(new Vector3(b.x, 0f, b.y));
                acc.V.Add(new Vector3(b.x, height, b.y)); acc.V.Add(new Vector3(a.x, height, a.y));
                acc.T.Add(v); acc.T.Add(v + 1); acc.T.Add(v + 2);
                acc.T.Add(v); acc.T.Add(v + 2); acc.T.Add(v + 3);
            }
            // Toit.
            int roofBase = acc.V.Count;
            for (int i = 0; i < n; i++) acc.V.Add(new Vector3(poly[i].x, height, poly[i].y));
            var tris = new List<int>();
            Triangulate(poly, tris);
            if (tris.Count == 0) { acc.V.RemoveRange(baseIdx, acc.V.Count - baseIdx); acc.T.RemoveRange(acc.T.Count - n * 6, n * 6); return false; }
            for (int i = 0; i < tris.Count; i++) acc.T.Add(roofBase + tris[i]);
            return true;
        }

        /// <summary>Triangulation par oreilles d'un polygone simple en sens horaire. Les triangles gardent le sens horaire.</summary>
        public static void Triangulate(List<Vector2> poly, List<int> tris)
        {
            var idx = new List<int>();
            for (int i = 0; i < poly.Count; i++) idx.Add(i);
            int guard = poly.Count * poly.Count + 10;
            while (idx.Count > 3 && guard-- > 0)
            {
                bool clipped = false;
                for (int i = 0; i < idx.Count; i++)
                {
                    int i0 = idx[(i + idx.Count - 1) % idx.Count], i1 = idx[i], i2 = idx[(i + 1) % idx.Count];
                    Vector2 a = poly[i0], b = poly[i1], c = poly[i2];
                    float cross = (b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x);
                    if (cross >= 0f) continue;            // sommet réflexe ou colinéaire (polygone horaire)
                    bool blocked = false;
                    for (int j = 0; j < idx.Count; j++)
                    {
                        int k = idx[j];
                        if (k == i0 || k == i1 || k == i2) continue;
                        if (PointInTriangle(poly[k], a, b, c)) { blocked = true; break; }
                    }
                    if (blocked) continue;
                    tris.Add(i0); tris.Add(i1); tris.Add(i2);
                    idx.RemoveAt(i);
                    clipped = true;
                    break;
                }
                if (!clipped) { tris.Clear(); return; }  // empreinte auto-intersectante : on abandonne ce bâtiment
            }
            if (idx.Count == 3) { tris.Add(idx[0]); tris.Add(idx[1]); tris.Add(idx[2]); }
        }

        static bool PointInTriangle(Vector2 p, Vector2 a, Vector2 b, Vector2 c)
        {
            float d1 = Sign(p, a, b), d2 = Sign(p, b, c), d3 = Sign(p, c, a);
            bool neg = d1 < 0f || d2 < 0f || d3 < 0f;
            bool pos = d1 > 0f || d2 > 0f || d3 > 0f;
            return !(neg && pos);
        }

        static float Sign(Vector2 p1, Vector2 p2, Vector2 p3) { return (p1.x - p3.x) * (p2.y - p3.y) - (p2.x - p3.x) * (p1.y - p3.y); }

        // ---------------------------------------------------------------- Repères
        static bool InsideAnyBuilding(float x, float z, OsmBuildingJson[] buildings)
        {
            for (int i = 0; i < buildings.Length; i++)
            {
                float[] p = buildings[i].pts;
                int n = p.Length / 2;
                float minX = float.MaxValue, maxX = float.MinValue, minZ = float.MaxValue, maxZ = float.MinValue;
                for (int k = 0; k < n; k++)
                {
                    float px = p[2 * k], pz = p[2 * k + 1];
                    if (px < minX) minX = px; if (px > maxX) maxX = px;
                    if (pz < minZ) minZ = pz; if (pz > maxZ) maxZ = pz;
                }
                if (x < minX || x > maxX || z < minZ || z > maxZ) continue;
                bool inside = false;
                for (int k = 0, j = n - 1; k < n; j = k++)
                {
                    float x1 = p[2 * j], z1 = p[2 * j + 1], x2 = p[2 * k], z2 = p[2 * k + 1];
                    if ((z1 > z) != (z2 > z) && x < (x2 - x1) * (z - z1) / (z2 - z1) + x1) inside = !inside;
                }
                if (inside) return true;
            }
            return false;
        }

        /// <summary>Si le repère est hors de tout bâtiment, il reste en place. Sinon : premier point de route (parmi les
        /// RelocateCandidates plus proches, à &lt;= MaxRelocate m) qui n'est dans aucun bâtiment. false si aucun.</summary>
        static bool RelocateToRoad(float px, float pz, OsmMapJson map, out float rx, out float rz, out bool moved)
        {
            rx = px; rz = pz; moved = false;
            if (!InsideAnyBuilding(px, pz, map.buildings)) return true;
            var cd = new float[RelocateCandidates]; var cx = new float[RelocateCandidates]; var cz = new float[RelocateCandidates];
            int count = 0;
            for (int r = 0; r < map.roads.Length; r++)
            {
                float[] q = map.roads[r].pts;
                for (int i = 0; i < q.Length / 2 - 1; i++)
                {
                    float ax = q[2 * i], az = q[2 * i + 1], vx = q[2 * i + 2] - ax, vz = q[2 * i + 3] - az;
                    float ln = vx * vx + vz * vz;
                    float t = ln <= 0f ? 0f : Mathf.Clamp01(((px - ax) * vx + (pz - az) * vz) / ln);
                    float qx = ax + t * vx, qz = az + t * vz;
                    float d = Mathf.Sqrt((px - qx) * (px - qx) + (pz - qz) * (pz - qz));
                    int pos = count < RelocateCandidates ? count : RelocateCandidates - 1;
                    if (count >= RelocateCandidates && d >= cd[pos]) continue;
                    while (pos > 0 && cd[pos - 1] > d) { cd[pos] = cd[pos - 1]; cx[pos] = cx[pos - 1]; cz[pos] = cz[pos - 1]; pos--; }
                    cd[pos] = d; cx[pos] = qx; cz[pos] = qz;
                    if (count < RelocateCandidates) count++;
                }
            }
            for (int c = 0; c < count; c++)
            {
                if (cd[c] > MaxRelocate) break;
                if (InsideAnyBuilding(cx[c], cz[c], map.buildings)) continue;
                rx = cx[c]; rz = cz[c]; moved = true;
                return true;
            }
            return false;
        }

        // ---------------------------------------------------------------- Lieux (POI) : données + un maillage par catégorie
        static readonly Color[] PoiColor =
        {
            Color.white, new Color(0.95f, 0.85f, 0.2f), new Color(0.2f, 0.85f, 0.45f), new Color(0.95f, 0.55f, 0.15f),
            new Color(0.9f, 0.2f, 0.2f), new Color(0.85f, 0.35f, 0.75f), new Color(0.25f, 0.55f, 0.95f)
        };
        static readonly float[] PoiHeight = { 0f, 7f, 6f, 3.5f, 7f, 4.5f, 3f };

        public static PoiCategory ParseCategory(string s)
        {
            if (string.IsNullOrEmpty(s)) return PoiCategory.Other;
            switch (s)
            {
                case "school": return PoiCategory.School;
                case "pharmacy": return PoiCategory.Pharmacy;
                case "shop": return PoiCategory.Shop;
                case "fuel": return PoiCategory.Fuel;
                case "restaurant": return PoiCategory.Restaurant;
                case "transport": return PoiCategory.Transport;
                default: return PoiCategory.Other;
            }
        }

        /// <summary>Conserve les lieux catégorisés de la zone jouable (liste Pois) et, si ShowPoiMarkers, les dessine avec
        /// UN SEUL maillage par catégorie (6 objets au maximum, sans collider) au lieu d'un objet par lieu.</summary>
        void BuildPlaces(OsmPlaceJson[] places)
        {
            if (places == null) return;
            var acc = new MeshAcc[PoiCategoryCount];
            for (int i = 0; i < places.Length; i++)
            {
                OsmPlaceJson p = places[i];
                PoiCategory c = ParseCategory(p.category);
                if (c == PoiCategory.Other || !Inside(p.x, p.z)) continue;
                if (Pois.Count >= MaxPois) { PoisTruncated = true; break; }
                Pois.Add(new Poi { OsmId = p.osm_id, OsmType = p.osm_type, Name = p.name, Kind = p.kind, Category = c, Position = new Vector3(p.x, 0f, p.z) });
                PoiCountByCategory[(int)c]++;
                if (!ShowPoiMarkers) continue;
                if (acc[(int)c] == null) acc[(int)c] = new MeshAcc();
                AddMarker(acc[(int)c], p.x, p.z, PoiHeight[(int)c]);
            }
            if (PoisTruncated) Debug.LogWarning("[OsmWorld] Plus de " + MaxPois + " lieux dans la zone : les suivants sont ignorés.");
            for (int c = 1; c < PoiCategoryCount; c++)
            {
                if (acc[c] == null || acc[c].V.Count == 0) continue;
                RequireSaneMesh("Lieux_" + (PoiCategory)c, acc[c].V, acc[c].T);
                var mesh = Own(new Mesh { name = "Lieux_" + (PoiCategory)c, indexFormat = UnityEngine.Rendering.IndexFormat.UInt32 });
                mesh.SetVertices(acc[c].V); mesh.SetTriangles(acc[c].T, 0);
                mesh.RecalculateNormals(); mesh.RecalculateBounds();
                var go = new GameObject("Lieux_" + (PoiCategory)c);
                go.transform.SetParent(transform, false);
                go.AddComponent<MeshFilter>().sharedMesh = mesh;
                var mr = go.AddComponent<MeshRenderer>();
                var mat = Mats.Lit(PoiColor[c], 0f, 0.3f);
                TryDoubleSided(mat);
                mr.sharedMaterial = mat;
                mr.shadowCastingMode = UnityEngine.Rendering.ShadowCastingMode.Off;
            }
        }

        static void AddMarker(MeshAcc acc, float x, float z, float h)
        {
            const float r = 0.3f;
            Vector3 c = new Vector3(x, h * 0.5f, z), up = new Vector3(0f, h, 0f);
            Vector3 b0 = new Vector3(x - r, 0f, z - r), b1 = new Vector3(x + r, 0f, z - r), b2 = new Vector3(x + r, 0f, z + r), b3 = new Vector3(x - r, 0f, z + r);
            Vector3 t0 = b0 + up, t1 = b1 + up, t2 = b2 + up, t3 = b3 + up;
            AddQuadOutward(acc, c, b0, b1, t1, t0); AddQuadOutward(acc, c, b1, b2, t2, t1);
            AddQuadOutward(acc, c, b2, b3, t3, t2); AddQuadOutward(acc, c, b3, b0, t0, t3);
            AddQuadOutward(acc, c, t0, t1, t2, t3);
        }

        /// <summary>Ajoute un quad dont la face visible est celle qui s'éloigne de 'center' (orientation vérifiée par calcul).</summary>
        static void AddQuadOutward(MeshAcc acc, Vector3 center, Vector3 a, Vector3 b, Vector3 c2, Vector3 d)
        {
            Vector3 n = Vector3.Cross(b - a, c2 - a);
            bool flip = Vector3.Dot(n, (a + b + c2 + d) * 0.25f - center) < 0f;
            int v = acc.V.Count;
            if (!flip) { acc.V.Add(a); acc.V.Add(b); acc.V.Add(c2); acc.V.Add(d); }
            else { acc.V.Add(d); acc.V.Add(c2); acc.V.Add(b); acc.V.Add(a); }
            acc.T.Add(v); acc.T.Add(v + 1); acc.T.Add(v + 2); acc.T.Add(v); acc.T.Add(v + 2); acc.T.Add(v + 3);
        }

        /// <summary>Lieu le plus proche (distance horizontale) d'une catégorie donnée.</summary>
        public bool TryGetNearestPoi(PoiCategory category, Vector3 from, out Poi nearest)
        {
            nearest = default(Poi);
            float best = float.MaxValue; bool found = false;
            for (int i = 0; i < Pois.Count; i++)
            {
                if (Pois[i].Category != category) continue;
                float dx = Pois[i].Position.x - from.x, dz = Pois[i].Position.z - from.z, d = dx * dx + dz * dz;
                if (d < best) { best = d; nearest = Pois[i]; found = true; }
            }
            return found;
        }

        /// <summary>Ajoute à 'results' les lieux dans le rayon (category == Other : toutes catégories). Retourne leur nombre.</summary>
        public int GetPoisNear(Vector3 center, float radius, List<Poi> results, PoiCategory category = PoiCategory.Other)
        {
            int n = 0; float r2 = radius * radius;
            for (int i = 0; i < Pois.Count; i++)
            {
                if (category != PoiCategory.Other && Pois[i].Category != category) continue;
                float dx = Pois[i].Position.x - center.x, dz = Pois[i].Position.z - center.z;
                if (dx * dx + dz * dz <= r2) { results.Add(Pois[i]); n++; }
            }
            return n;
        }

        // ---------------------------------------------------------------- Attribution ODbL
        GUIStyle attributionStyle;

        /// <summary>Affiche "© OpenStreetMap contributors" en bas à droite tant que la carte OSM est active.</summary>
        void OnGUI()
        {
            if (!ShowAttribution || string.IsNullOrEmpty(Attribution)) return;
            if (attributionStyle == null)
            {
                attributionStyle = new GUIStyle(GUI.skin.label) { alignment = TextAnchor.LowerRight };
                attributionStyle.normal.textColor = new Color(1f, 1f, 1f, 0.6f);
            }
            attributionStyle.fontSize = Mathf.Max(10, Screen.height / 50);
            GUI.Label(new Rect(0f, Screen.height - Screen.height / 20f, Screen.width - 8f, Screen.height / 20f), Attribution, attributionStyle);
        }

        // ---------------------------------------------------------------- Chargement par zones
        void Update()
        {
            if (Target == null) return;
            timer -= Time.unscaledDeltaTime;
            if (timer > 0f) return;
            timer = 0.5f;
            float r = QualityProfile.UseLowProfile ? 170f : 260f;
            Vector3 p = Target.position;
            for (int i = 0; i < chunks.Count; i++)
            {
                Vector3 d = chunks[i].Center - p; d.y = 0f;
                bool on = d.sqrMagnitude < (r + 90f) * (r + 90f);
                if (chunks[i].Go.activeSelf != on) chunks[i].Go.SetActive(on);
            }
        }
    }
}
