// RepoSim feature/mask/policy parity reference in C# (schema v2, 44 features).
// Validated against docs/feature_parity_fixtures.json; intended as the portable
// core for the live RepoBot NeuralDecision/BotController adapter.
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace RepoSimParity
{
    static class Program
    {
        static readonly string[] Options = { "CONTINUE", "CROUCH_FREEZE", "MOVE_TO_COVER", "FLEE", "GRAB_THROW" };
        static readonly HashSet<string> CoverClass = new() { "headman", "huntsman", "snatcher", "cleanup", "clown", "bella",
            "rugrat", "peeper", "heart", "mentalist", "birthday", "headgrab" };
        static readonly HashSet<string> LookUnderClass = new() { "trudge", "robe", "reaper" };
        static readonly HashSet<string> AvoidHide = new() { "reaper", "shadow", "duck", "elsa", "oogly", "banger", "tumbler", "loom", "unknown" };
        static readonly (double speed, double notice, double rng, bool lookunder, bool explosive) DefaultSpec = (0.0, 0.0, 0.0, false, false);
        static readonly Dictionary<string, (double speed, double notice, double rng, bool lookunder, bool explosive)> Specs = new()
        {
            ["trudge"] = (0.8, 7.0, 5.2, true, false),
            ["robe"] = (0.8, 5.0, 2.4, true, false),
            ["headman"] = (3.0, 8.0, 2.2, false, false),
            ["huntsman"] = (2.2, 14.0, 25.0, false, false),
            ["snatcher"] = (4.7, 9.0, 2.8, false, false),
            ["gnome"] = (1.6, 8.0, 1.7, false, false),
            ["cleanup"] = (3.2, 11.0, 5.0, false, true),
            ["clown"] = (1.5, 8.0, 2.2, false, false),
            ["bella"] = (3.5, 8.0, 2.2, false, false),
            ["animal"] = (5.0, 8.0, 2.2, false, false),
            ["reaper"] = (3.0, 8.0, 2.0, true, false),
            ["rugrat"] = (2.8, 9.0, 5.0, false, false),
            ["spewer"] = (8.0, 8.0, 1.8, false, false),
            ["duck"] = (5.0, 9.0, 1.8, false, false),
            ["tick"] = (4.0, 7.0, 2.0, false, false),
            ["shadow"] = (0.0, 20.0, 2.2, false, false),
            ["peeper"] = (0.0, 20.0, 20.0, false, false),
            ["elsa"] = (2.8, 9.0, 2.2, false, false),
            ["oogly"] = (5.0, 20.0, 1.8, false, false),
            ["gambit"] = (1.3, 3.0, 2.0, false, false),
            ["heart"] = (2.0, 10.0, 6.0, false, false),
            ["mentalist"] = (2.5, 11.0, 9.0, false, false),
            ["banger"] = (3.0, 7.0, 4.5, false, true),
            ["birthday"] = (2.5, 8.0, 2.2, false, false),
            ["bowtie"] = (3.0, 8.0, 2.0, false, false),
            ["hidden"] = (2.5, 7.0, 2.0, false, false),
            ["upscream"] = (2.5, 7.0, 1.5, false, false),
            ["virus"] = (2.0, 6.0, 1.8, false, false),
            ["tumbler"] = (3.5, 8.0, 2.2, false, false),
            ["headgrab"] = (3.0, 8.0, 2.2, false, false),
            ["loom"] = (0.0, 4.0, 2.5, false, false),
            ["unknown"] = (3.0, 10.0, 6.0, false, false),
        };

        sealed class Enemy
        {
            public string Type = "", State = "";
            public double X, Z, Heading, UnseenT, StateT, Closing;
            public bool Alerted, Aiming, Investigating;
            public Enemy Clone() => (Enemy)MemberwiseClone();
        }

        sealed class Env
        {
            public double ThreatCount, WallMin, ExtDist, ExtractionT, LootDist;
            public bool CoverAvailable = true, Los = true, OnScreen = true, ExtractionActive;
            public Enemy Second;
        }

        sealed class Input
        {
            public double[] State = new double[10];
            public Enemy Enemy = new();
            public Env Env = new();
        }

        static double Wrap(double a)
        {
            while (a > Math.PI) a -= 2 * Math.PI;
            while (a < -Math.PI) a += 2 * Math.PI;
            return a;
        }

        static bool IsChasing(Enemy e)
        {
            string st = (e.State ?? "").ToLowerInvariant();
            return e.Alerted && !(st.Contains("investigat") || st.Contains("sneak") || st.StartsWith("leave"));
        }

        static double[] Features(Input inp)
        {
            double[] s = inp.State;
            double x = s[0], z = s[1], heading = s[2], hp = s[3], carrying = s[4], value = s[5];
            double crouch = s[6], sprint = s[7], speed = s[8], stamina = s[9];
            Enemy e = inp.Enemy; Env env = inp.Env;
            string nm = e.Type;
            var spec = Specs.TryGetValue(nm, out var sp) ? sp : DefaultSpec;
            double dx = e.X - x, dz = e.Z - z;
            double dist = Math.Max(0.05, Math.Sqrt(dx * dx + dz * dz));
            double ang = Wrap(Math.Atan2(dx, dz) - heading);
            bool look = LookUnderClass.Contains(nm);
            bool coverClass = CoverClass.Contains(nm);
            double[] t2 = new double[8];
            if (env.Second != null)
            {
                Enemy sec = env.Second;
                double dx2 = sec.X - x, dz2 = sec.Z - z;
                double a2 = Wrap(Math.Atan2(dx2, dz2) - heading);
                var sp2 = Specs.TryGetValue(sec.Type, out var s2) ? s2 : DefaultSpec;
                t2 = new double[]
                {
                    1.0 / (1.0 + Math.Sqrt(dx2 * dx2 + dz2 * dz2)), Math.Sin(a2), Math.Cos(a2),
                    IsChasing(sec) ? 1.0 : 0.0, sec.Aiming ? 1.0 : 0.0,
                    CoverClass.Contains(sec.Type) ? 1.0 : 0.0, LookUnderClass.Contains(sec.Type) ? 1.0 : 0.0,
                    s2.explosive ? 1.0 : 0.0
                };
            }
            bool hasLoot = env.LootDist > 0 || env.ExtractionActive ? true : false; // overwritten below
            // Loot presence is encoded via env.LootDist >= 0 when set; caller uses NaN for None => use separate flag.
            double lootFlag = double.IsNaN(env.LootDist) ? 0.0 : 1.0;
            double lootDist = double.IsNaN(env.LootDist) ? 0.0 : Math.Min(1.5, env.LootDist / 20.0);
            double[] f = new double[44];
            int i = 0;
            f[i++] = Math.Min(1.5, dist / 12.0);
            f[i++] = 1.0 / (1.0 + dist);
            f[i++] = Math.Max(-1.0, Math.Min(1.0, e.Closing));
            f[i++] = Math.Sin(ang);
            f[i++] = Math.Cos(ang);
            f[i++] = e.Alerted ? 1.0 : 0.0;
            f[i++] = e.Aiming ? 1.0 : 0.0;
            f[i++] = env.CoverAvailable ? 1.0 : 0.0;
            f[i++] = (spec.lookunder && e.Alerted) ? 1.0 : 0.0;
            f[i++] = nm == "gnome" ? 1.0 : 0.0;
            f[i++] = coverClass ? 1.0 : 0.0;
            f[i++] = look ? 1.0 : 0.0;
            f[i++] = spec.explosive ? 1.0 : 0.0;
            f[i++] = env.ThreatCount / 4.0;
            f[i++] = Math.Max(0.0, Math.Min(1.0, hp / 100.0));
            f[i++] = carrying != 0 ? 1.0 : 0.0;
            f[i++] = Math.Log(1.0 + Math.Max(0.0, value)) / 10.0;
            f[i++] = crouch != 0 ? 1.0 : 0.0;
            f[i++] = sprint != 0 ? 1.0 : 0.0;
            f[i++] = Math.Min(1.5, speed / 5.0);
            f[i++] = stamina < 0.35 ? 1.0 : 0.0;
            f[i++] = env.WallMin;
            f[i++] = Math.Min(1.5, env.ExtDist / 20.0);
            f[i++] = Math.Cos(ang) < -0.3 ? 1.0 : 0.0;
            f[i++] = e.Investigating ? 1.0 : 0.0;
            f[i++] = dist <= 2.5 ? 1.0 : 0.0;
            f[i++] = hp < 40.0 ? 1.0 : 0.0;
            f[i++] = env.Los ? 0.0 : 1.0;
            f[i++] = Math.Min(5.0, Math.Max(0.0, e.UnseenT)) / 5.0;
            f[i++] = e.Aiming ? Math.Min(1.5, Math.Max(0.0, e.StateT) / 2.0) : 0.0;
            f[i++] = env.OnScreen ? 1.0 : 0.0;
            f[i++] = Math.Cos(e.Heading - Math.Atan2(-dx, -dz));
            for (int k = 0; k < 8; k++) f[i++] = t2[k];
            f[i++] = lootFlag;
            f[i++] = lootDist;
            f[i++] = env.ExtractionActive ? 1.0 : 0.0;
            f[i++] = env.ExtractionT / 5.0;
            return f;
        }

        static double[] Mask(Input inp)
        {
            Enemy e = inp.Enemy; Env env = inp.Env; double[] s = inp.State;
            string nm = e.Type;
            var spec = Specs.TryGetValue(nm, out var sp) ? sp : DefaultSpec;
            double x = s[0], z = s[1], hp = s[3], carrying = s[4], value = s[5];
            double dist = Math.Sqrt(Math.Pow(e.X - x, 2) + Math.Pow(e.Z - z, 2));
            bool look = LookUnderClass.Contains(nm);
            bool coverAvail = env.CoverAvailable;
            bool hardExplosive = spec.explosive && dist <= 7.5;
            bool alerted = e.Alerted;
            bool losNow = env.Los;
            bool avoidHide = AvoidHide.Contains(nm) && alerted;
            double[] allowed = new double[5];
            for (int opt = 0; opt < 5; opt++)
            {
                int final = opt;
                if (nm == "gnome")
                {
                    if (!(carrying != 0) && dist <= 2.35) final = opt == 4 ? 4 : 0;
                    else final = (opt == 0 || opt == 3) ? opt : 0;
                }
                else if (look && opt != 3 && (alerted || dist <= Math.Max(4.0, spec.rng + 2.0)))
                    final = 3;
                else if (!alerted && !e.Aiming && !e.Investigating && dist > 3.0
                         && !(look && dist <= Math.Max(4.0, spec.rng + 2.0)))
                    final = 0;
                else if (nm == "snatcher" && alerted && coverAvail && opt == 3)
                    final = 2;
                else if (hardExplosive)
                {
                    if (opt == 3) final = 3;
                    else if (opt == 2 && coverAvail) final = 2;
                    else if (opt == 1 && !losNow) final = 1;
                    else final = 3;
                }
                else
                {
                    bool crouchSafe = !look && !spec.explosive && (!alerted || !losNow) && !avoidHide;
                    if ((opt == 1 || opt == 2) && !crouchSafe)
                    {
                        if (CoverClass.Contains(nm) && !avoidHide)
                        {
                            if (opt == 2 && coverAvail) final = 2;
                            else if (opt == 1 && !losNow) final = 1;
                            else final = 3;
                        }
                        else final = 3;
                    }
                    else if (opt == 4) final = crouchSafe ? 1 : 3;
                    else
                    {
                        bool snatcherNear = nm == "snatcher" && dist <= spec.notice;
                        bool hardChase = (alerted && CoverClass.Contains(nm) && dist <= Math.Max(4.0, spec.rng + 1.5)) || snatcherNear;
                        if (opt == 0 && hardChase) final = (coverAvail && !avoidHide) ? 2 : 3;
                    }
                }
                allowed[opt] = final == opt ? 1.0 : 0.0;
            }
            return allowed;
        }

        sealed class Policy
        {
            public double[] Mean, Std;
            public double[][] W1; public double[] B1;
            public double[][] W2; public double[] B2;
            public int FeatureCount, Hidden;

            public static Policy Load(string path)
            {
                using var doc = JsonDocument.Parse(File.ReadAllText(path));
                var root = doc.RootElement;
                int ver = root.TryGetProperty("feature_schema_version", out var v) && v.ValueKind == JsonValueKind.Number ? v.GetInt32() : 1;
                var mean = root.GetProperty("mean").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                var std = root.GetProperty("std").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                int n = mean.Length;
                if (!((ver == 1 && n == 28) || (ver == 2 && n == 44)))
                    throw new Exception($"unsupported feature schema v{ver} with {n} features");
                int pad = 44 - n;
                var p = new Policy { FeatureCount = 44 };
                p.Mean = mean.Concat(Enumerable.Repeat(0.0, pad)).ToArray();
                p.Std = std.Concat(Enumerable.Repeat(1.0, pad)).Select(x => x < 1e-4 ? 1.0 : x).ToArray();
                var w = root.GetProperty("weights");
                var w1 = w.GetProperty("W1").EnumerateArray().Select(row => row.EnumerateArray().Select(x => x.GetDouble()).ToArray()).ToList();
                for (int k = 0; k < pad; k++) w1.Add(new double[w1[0].Length]);
                p.W1 = w1.ToArray();
                p.B1 = w.GetProperty("b1").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                p.W2 = w.GetProperty("W2").EnumerateArray().Select(row => row.EnumerateArray().Select(x => x.GetDouble()).ToArray()).ToArray();
                p.B2 = w.GetProperty("b2").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                p.Hidden = p.B1.Length;
                return p;
            }

            public (double[] logits, double[] probs, int action) Eval(double[] f, double[] mask)
            {
                var x = new double[44];
                for (int i = 0; i < 44; i++) x[i] = (f[i] - Mean[i]) / Std[i];
                var h = new double[Hidden];
                for (int j = 0; j < Hidden; j++)
                {
                    double sum = B1[j];
                    for (int i = 0; i < 44; i++) sum += x[i] * W1[i][j];
                    h[j] = Math.Tanh(sum);
                }
                var logits = new double[5];
                for (int k = 0; k < 5; k++)
                {
                    double sum = B2[k];
                    for (int j = 0; j < Hidden; j++) sum += h[j] * W2[j][k];
                    logits[k] = sum;
                }
                double max = double.NegativeInfinity;
                var z = new double[5];
                for (int k = 0; k < 5; k++)
                {
                    z[k] = mask[k] > 0.5 ? logits[k] : -1e9;
                    if (z[k] > max) max = z[k];
                }
                double denom = 0; var p = new double[5];
                for (int k = 0; k < 5; k++) { p[k] = Math.Exp(z[k] - max); denom += p[k]; }
                int best = 0;
                for (int k = 0; k < 5; k++) { p[k] /= denom; if (p[k] > p[best]) best = k; }
                return (logits, p, best);
            }
        }

        static Input ParseInput(JsonElement el)
        {
            var inp = new Input();
            var st = el.GetProperty("player_state");
            int si = 0; foreach (var v in st.EnumerateArray()) inp.State[si++] = v.GetDouble();
            inp.Enemy = ParseEnemy(el.GetProperty("enemy"));
            var envEl = el.GetProperty("env");
            var env = new Env();
            env.ThreatCount = Num(envEl, "threat_count", 0);
            env.WallMin = Num(envEl, "wall_min", 0);
            env.ExtDist = Num(envEl, "ext_dist", 0);
            env.CoverAvailable = Bool(envEl, "cover_available", false);
            env.Los = Bool(envEl, "los", true);
            env.OnScreen = Bool(envEl, "on_screen", true);
            env.ExtractionActive = Bool(envEl, "extraction_active", false);
            env.ExtractionT = Num(envEl, "extraction_t", 0);
            if (envEl.TryGetProperty("loot_dist", out var ld) && ld.ValueKind == JsonValueKind.Number) env.LootDist = ld.GetDouble();
            else env.LootDist = double.NaN;
            if (envEl.TryGetProperty("second", out var sec) && sec.ValueKind == JsonValueKind.Object) env.Second = ParseEnemy(sec);
            inp.Env = env;
            return inp;
        }

        static Enemy ParseEnemy(JsonElement el)
        {
            return new Enemy
            {
                Type = Str(el, "type", ""), State = Str(el, "state", ""),
                X = Num(el, "x", 0), Z = Num(el, "z", 0), Heading = Num(el, "heading", 0),
                UnseenT = Num(el, "unseen_t", 0), StateT = Num(el, "state_t", 0), Closing = Num(el, "closing", 0),
                Alerted = Bool(el, "alerted", false), Aiming = Bool(el, "aiming", false),
                Investigating = Bool(el, "investigating", false),
            };
        }

        static double Num(JsonElement e, string name, double def) => e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.Number ? v.GetDouble() : def;
        static bool Bool(JsonElement e, string name, bool def) => e.TryGetProperty(name, out var v) && (v.ValueKind == JsonValueKind.True || v.ValueKind == JsonValueKind.False) ? v.GetBoolean() : def;
        static string Str(JsonElement e, string name, string def) => e.TryGetProperty(name, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : def;

        static int Main(string[] args)
        {
            string fixturePath = args.Length > 0 ? args[0] : "docs/feature_parity_fixtures.json";
            var doc = JsonDocument.Parse(File.ReadAllText(fixturePath));
            var root = doc.RootElement;
            string policyRel = root.GetProperty("policy").GetProperty("path").GetString();
            string policyPath = File.Exists(policyRel) ? policyRel : Path.Combine(Path.GetDirectoryName(Path.GetDirectoryName(Path.GetFullPath(fixturePath))), policyRel);
            var pol = Policy.Load(policyPath);
            double ftol = 1e-4, ltol = 1e-4, ptol = 1e-5;
            int checkedCases = 0, checkedSteps = 0, failures = 0;

            void Check(string id, JsonElement expected, Input inp)
            {
                var f = Features(inp);
                var mask = Mask(inp);
                var (logits, probs, action) = pol.Eval(f, mask);
                var ef = expected.GetProperty("features").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                var em = expected.GetProperty("mask").EnumerateArray().Select(x => x.GetBoolean()).ToArray();
                var elg = expected.GetProperty("logits").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                var ep = expected.GetProperty("probs").EnumerateArray().Select(x => x.GetDouble()).ToArray();
                int ea = expected.GetProperty("action").GetInt32();
                double maxF = 0, maxL = 0, maxP = 0;
                for (int i = 0; i < 44; i++) maxF = Math.Max(maxF, Math.Abs(f[i] - ef[i]));
                for (int k = 0; k < 5; k++)
                {
                    if ((mask[k] > 0.5) != em[k]) { failures++; Console.WriteLine($"FAIL {id}: mask[{k}] expected {em[k]} got {mask[k] > 0.5}"); }
                    maxL = Math.Max(maxL, Math.Abs(logits[k] - elg[k]));
                    maxP = Math.Max(maxP, Math.Abs(probs[k] - ep[k]));
                }
                if (maxF > ftol) { failures++; Console.WriteLine($"FAIL {id}: max feature err {maxF:E3}"); }
                if (maxL > ltol) { failures++; Console.WriteLine($"FAIL {id}: max logit err {maxL:E3}"); }
                if (maxP > ptol) { failures++; Console.WriteLine($"FAIL {id}: max prob err {maxP:E3}"); }
                if (action != ea) { failures++; Console.WriteLine($"FAIL {id}: action expected {ea} got {action}"); }
            }

            foreach (var c in root.GetProperty("cases").EnumerateArray())
            {
                Check(c.GetProperty("id").GetString(), c.GetProperty("expected"), ParseInput(c.GetProperty("input")));
                checkedCases++;
            }
            if (root.TryGetProperty("sequences", out var seqs))
            {
                foreach (var seq in seqs.EnumerateArray())
                    foreach (var step in seq.GetProperty("steps").EnumerateArray())
                    {
                        Check(seq.GetProperty("sequence_id").GetString() + "@" + step.GetProperty("t").GetDouble(), step.GetProperty("expected"), ParseInput(step.GetProperty("input")));
                        checkedSteps++;
                    }
            }
            Console.WriteLine($"checked {checkedCases} cases + {checkedSteps} sequence steps; failures={failures}");
            return failures == 0 ? 0 : 1;
        }
    }
}
