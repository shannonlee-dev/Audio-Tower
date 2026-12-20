// Audio Tower VER5, VER7 and VER9. The pitch detector and fractional cycle reader are shared
// with Classic. Note timing, consonant handling and envelope transfer live here.
#pragma once
#include "dsp/classic_tune.h"
#include <array>
#include <cmath>
#include <vector>

namespace ta {

// Stage (VER8) uses Grip's note logic with a tighter hold (vibrato flattened). Its mix is
// VocalChain level 3. Without a manual key, Grip, Clean and Stage use the key detected from
// the singing; Glide stays chromatic.
enum VoiceEngine { Grip = 3, Glide, Clean, Stage };

// Estimate the vocal tract on the unshifted vowel. An all-pole model is only
// evaluated as a spectrum (never a recursive synthesis filter). Convert the
// bounded envelope ratio to a symmetric FIR and interpolate it between hops.
class GripFormants {
    static constexpr int order = 18;
    static constexpr double pi = 3.141592653589793;
    const double rate_;
    const int stride_, hop_, radius_, bins_;
    const double lowpass_;
    std::vector<double> history_, window_, signal_, basis_, target_, kernel_, step_, audio_;
    double lp1_ = 0, lp2_ = 0, prev_ = 0;
    int dec_ = 0, write_ = 0, cursor_ = 0, count_ = 0;

    using Model = std::array<double, order + 1>;
    bool fit(Model& a) {
        const int size = static_cast<int>(history_.size());
        for (int i = 0; i < size; ++i)
            signal_[i] = history_[(write_ + i) % size] * window_[i];
        Model r{};
        for (int k = 0; k <= order; ++k)
            for (int i = k; i < size; ++i) r[k] += signal_[i] * signal_[i - k];
        if (r[0] < 1e-6) return false;
        // Levinson-Durbin with diagonal loading and modest bandwidth expansion
        // so harmonics of a high voice are not mistaken for narrow resonances.
        a[0] = 1;
        double error = r[0] * 1.004;
        for (int k = 1; k <= order; ++k) {
            double sum = r[k];
            for (int i = 1; i < k; ++i) sum += a[i] * r[k-i];
            double reflection = std::clamp(-sum / error, -.985, .985);
            const auto old = a;
            for (int i = 1; i <= k; ++i) a[i] += reflection * old[k-i];
            error *= 1 - reflection * reflection;
        }
        double power = 1;
        for (int i = 1; i <= order; ++i) a[i] *= (power *= .99);
        return true;
    }

    static double denominator(const Model& a, double omega) {
        const double c = std::cos(omega), s = std::sin(omega);
        double re = a[order], im = 0;
        for (int k = order-1; k >= 0; --k) {
            double next = re*c - im*s + a[k];
            im = re*s + im*c;
            re = next;
        }
        return re*re + im*im + 1e-8;
    }

    void update(double ratio, double voice, int engine) {
        std::fill(target_.begin(), target_.end(), 0.);
        Model model{};
        if (voice > .1 && fit(model)) {
            // Undo formant drift introduced by resampling. Use a small fixed
            // downward tilt in resonance position, strongest on the first vowel peak.
            const double top = std::min(4900., .44 * rate_ / stride_);
            for (int b = 1; b < bins_; ++b) {
                double hz = .5 * rate_ * b / bins_;
                if (hz >= top) break;
                const double w = pi * stride_ * b / bins_;
                double warp = .972 + .028 * std::clamp((hz-800)/1400, 0., 1.);
                if (engine == Clean) warp = 1;
                if (engine == Glide) warp = 1 + .15*(ratio-1);
                double gain = std::sqrt(denominator(model, w/ratio) / denominator(model, w/warp));
                // The vocal mix already adds presence. Soften its upper band
                // on vowels only, leaving consonant brightness intact.
                const double tilt = engine == Grip ? -.105 : 0;
                gain *= 1 + tilt*std::clamp((hz-1600)/900., 0., 1.);
                const double taper = std::clamp((top-hz)/800., 0., 1.);
                // Compensate for smoothing by the short Hann kernel. Limit
                // requested gain to 0.4..2 even at a deep spectral notch.
                const double delta = std::clamp(2*(gain-1), -.60, 1.) * voice * taper;
                const double* row = &basis_[b*(radius_+1)];
                for (int i = 0; i <= radius_; ++i) target_[i] += delta * row[i];
            }
        }
        for (int i = 0; i <= radius_; ++i) step_[i] = (target_[i]-kernel_[i])/hop_;
    }

public:
    explicit GripFormants(double rate)
        : rate_(rate), stride_(std::max(1, int(std::round(rate / 12000)))),
          hop_(int(std::round(rate*.004))), radius_(int(std::round(rate*.0022))),
          bins_(2*radius_), lowpass_(1-std::exp(-2*pi*4800/rate)),
          history_(int(std::round(rate*.022/stride_))), window_(history_.size()), signal_(history_.size()),
          basis_(bins_*(radius_+1)), target_(radius_+1), kernel_(radius_+1), step_(radius_+1),
          audio_(2*(2*radius_+1)) {
        for (size_t i = 0; i < window_.size(); ++i)
            window_[i] = .5 - .5*std::cos(2*pi*i/(window_.size()-1));
        for (int b = 1; b < bins_; ++b)
            for (int i = 0; i <= radius_; ++i)
                basis_[b*(radius_+1)+i] = (.5+.5*std::cos(pi*i/radius_))*std::cos(pi*i*b/bins_)/bins_;
    }
    int latency() const { return radius_; }
    void reset() {
        for (auto* v : {&history_, &audio_, &kernel_, &step_}) std::fill(v->begin(), v->end(), 0.);
        dec_ = write_ = cursor_ = count_ = 0;
        lp1_ = lp2_ = prev_ = 0;
    }
    float tick(float dry, float shifted, double ratio, double voice, int engine) {
        lp1_ += lowpass_*(dry-lp1_);
        lp2_ += lowpass_*(lp1_-lp2_);
        if (++dec_ == stride_) {
            dec_ = 0;
            history_[write_] = lp2_ - .96*prev_;
            prev_ = lp2_;
            if (++write_ == int(history_.size())) write_ = 0;
        }
        if (++count_ == hop_) {
            count_ = 0;
            update(ratio, voice, engine);
        }
        const int size = 2*radius_+1;
        audio_[cursor_] = audio_[cursor_+size] = shifted;
        const double* mid = &audio_[cursor_+radius_+1];
        if (++cursor_ == size) cursor_ = 0;
        kernel_[0] += step_[0];
        double delta = mid[0]*kernel_[0];
        for (int i = 1; i <= radius_; ++i) {
            kernel_[i] += step_[i];
            delta += (mid[-i]+mid[i])*kernel_[i];
        }
        return static_cast<float>(mid[0]+voice*delta);
    }
};

class GripTune {
    ClassicTune detector_;
    CycleShifter reader_;
    GripFormants formants_;
    const double rate_, attack_, release_, lock_, periodSmooth_;
    const int confirm_, transition_;
    std::vector<float> lookahead_;
    size_t pos_ = 0;
    TuneState state_{};
    double ratio_ = 1, period_ = 0, gate_ = 0, goal_ = 0;
    double power_ = 0, high_ = 0, last_ = 0;
    float held_ = 0, candidate_ = 0;
    int pending_ = 0, edge_ = 0;
    int engine_, quiet_ = 0, cooldown_ = 0;
    bool armed_ = true;
    // Cache pitch classes that have settled during this phrase. A slide
    // through a new pitch is weaker evidence than a return to a familiar one.
    std::array<int, 12> familiarity_{};
    int pitchClass_ = 0, heard_ = 0, silence_ = 0, centered_ = 0;

    void clearPhrase() {
        heard_ = silence_ = centered_ = 0;
        familiarity_.fill(0);
    }

    static int pitchClass(double hz) {
        return (int(std::round(69+12*std::log2(hz/440)))%12+12)%12;
    }
    double envelope_ = 0, center_ = 0, trail_ = 0;
    const double slow_, glide_, snap_;

    // Grip, Clean and Stage without a manual key (version 20; Stage from the start). The key
    // comes from a pitch-class histogram of the sung notes (~7 s memory, decided after
    // ~1.6 s of singing, changed only when clearly better), as in HardTune MAX; until then
    // the notes are chromatic. With a manual key nothing here runs. Glide stays chromatic.
    bool stage_ = false, manualKey_ = false;
    bool autoKey() const { return engine_ != Glide && !manualKey_; }
    int autoKey_ = -1, keyHop_ = 0, keyCount_ = 0;
    std::array<float, 12> hist_{};
    const int keyStride_;      // samples per histogram update (~5.3 ms)
    const double stageLock_;   // Stage's hold on a note (2.5 ms; Grip 7.6 ms)

    void trackKey(double hz) {
        if (++keyHop_ < keyStride_) return;
        keyHop_ = 0;
        for (float& h : hist_) h *= .9993f;
        hist_[pitchClass(hz)] += 1;
        if (++keyCount_ < 40) return;
        keyCount_ = 0;
        float total = 0;
        for (float h : hist_) total += h;
        if (total < 300) return;
        static constexpr int major[7] = {0, 2, 4, 5, 7, 9, 11};
        int best = -1;
        float bestScore = -1, current = -1;
        for (int k = 0; k < 12; ++k) {
            float in = 0;
            for (int d : major) in += hist_[(k+d)%12];
            const float triad = 2*hist_[k] + hist_[(k+4)%12] + hist_[(k+7)%12] + hist_[(k+9)%12];  // I and vi
            const float score = in/total + .02f*triad/total;
            if (score > bestScore) { bestScore = score; best = k; }
            if (k == autoKey_) current = score;
        }
        if (autoKey_ < 0 || bestScore > current + .04f) {
            autoKey_ = best;
            detector_.setKey(autoKey_, false);
        }
    }

    // Rearm on a short consonant or energy trough even if the note never changed.
    bool articulation(bool consonant, bool valid) {
        envelope_ += slow_*(power_-envelope_);
        if (cooldown_) --cooldown_;
        if (valid) silence_ = 0;
        else if (++silence_ >= rate_*1.2) clearPhrase();
        if (consonant || power_ < .13*envelope_) {
            if (quiet_ < rate_*.002) ++quiet_;
            else armed_ = true;
        } else {
            quiet_ = 0;
            if (valid && armed_ && !cooldown_ && power_ > .42*envelope_) {
                edge_ = transition_;
                cooldown_ = int(rate_*.045);
                armed_ = false;
                return true;
            }
        }
        return false;
    }

    // Keep a passing pitch near the boundary on its old note. A singer who
    // reaches the new center or starts a new syllable need not wait as long.
    int gripConfirm(double pitch, double next) const {
        if (std::abs(pitch/held_-1) > .155) return confirm_;
        if (centered_ >= rate_*.012) return confirm_;
        if (heard_ > rate_*.9 && familiarity_[pitchClass_] < rate_*.035)
            return int(rate_*.055);
        if (std::abs(pitch/next-1) < .012) return int(rate_*.008);
        return int(rate_*.032);
    }

    // A moving pitch trails its recent average. Let it pass between notes.
    // Once stationary, correct the slow center while retaining fast vibrato.
    double glideGoal(double pitch) {
        if (!center_) center_ = trail_ = pitch;
        trail_ += slow_*(pitch-trail_);
        center_ += glide_*(pitch-center_);
        const double movement = std::abs(pitch/trail_-1);
        const double settle = std::clamp((.035-movement)/.026, 0., 1.);
        const double error = held_/pitch-1;
        const double drift = std::clamp(held_/center_-1, -.055, .055);
        return 1 + settle*(.25*error + .75*drift);
    }

    // Clean follows the pitch contour, independent of register. On a steady
    // vowel the current pitch stays close to its 12 ms average. Rapid speech
    // and scoops move away from it, so release part of the correction until
    // the contour settles. No phrase memory or synthesized attack.
    const double contour_ = 1-std::exp(-1/(rate_*.012));
    const double retune_ = 1-std::exp(-1/(rate_*.00165));

    float cleanSample(float dry, bool valid) {
        if (valid) {
            const double hz = state_.detectedHz;
            if (!center_) {
                center_ = hz;
                period_ = rate_/hz;
            }
            center_ += contour_*(hz-center_);
            period_ += periodSmooth_*(rate_/hz-period_);
            const double movement = std::abs(hz/center_-1);
            const double settled = std::clamp((.038-movement)/.026, 0., 1.);
            const double depth = .56 + .43*settled;
            const double correction = std::clamp(state_.targetHz/hz-1, -.06, .06);
            goal_ = 1 + depth*correction;
        } else {
            goal_ = 1;
            if (gate_ < .02) center_ = 0;
        }
        ratio_ += (valid ? retune_ : release_)*(goal_-ratio_);
        const float y = reader_.tick(dry, ratio_, center_ ? period_ : 0);
        return formants_.tick(dry, y, ratio_, gate_, Clean);
    }

    float tick(float x) {
        const bool fresh = detector_.observe(x);
        state_ = detector_.state();
        const float dry = lookahead_[pos_];
        lookahead_[pos_] = x;
        if (++pos_ == lookahead_.size()) pos_ = 0;

        // Frication and breath attacks can coexist with the detector's last
        // valid period. Never drag a held pitch through such a consonant.
        const double diff = dry-last_;
        last_ = dry;
        power_ += attack_*(dry*dry-power_);
        high_ += attack_*(diff*diff-high_);
        const bool consonant = high_ > .49*power_ || power_ < .000012;
        const bool valid = fresh && !consonant && state_.targetHz > 0;
        const bool onset = engine_ == Grip && articulation(consonant, valid);
        if (valid && autoKey()) trackKey(state_.detectedHz);
        gate_ += (valid ? attack_ : release_)*((valid ? 1. : 0.)-gate_);

        if (engine_ == Clean) return cleanSample(dry, valid);
        if (valid) {
            const float next = state_.targetHz;
            const double p = rate_/state_.detectedHz;
            if (!held_) {
                held_ = next;
                period_ = p;
                edge_ = transition_;
            }
            // A sustained target change gets a short, hard edge. Cancel a
            // candidate that returns immediately to the held note.
            if (next != candidate_) {
                candidate_ = next;
                pending_ = 0;
                if (engine_ == Grip) {
                    pitchClass_ = pitchClass(next);
                    centered_ = 0;
                }
            }
            if (engine_ == Grip && next != held_) {
                if (std::abs(state_.detectedHz/next-1) < .006) ++centered_;
                else centered_ = 0;
            }
            if (engine_ == Grip && next == held_) {
                if (heard_ < rate_) ++heard_;
                if (familiarity_[pitchClass_] < rate_*.04) ++familiarity_[pitchClass_];
            }
            const int wait = engine_ == Grip ? gripConfirm(state_.detectedHz, next) : confirm_;
            if (next != held_ && (onset || ++pending_ >= wait)) {
                held_ = next;
                edge_ = transition_;
            }
            period_ += periodSmooth_*(p-period_);
            const double correction = double(held_)/state_.detectedHz;
            // Grip can hold a full tone through a bend before the next note.
            goal_ = engine_ == Grip ? std::clamp(correction, .87, 1.15)
                                      : std::clamp(correction, .91, 1.10);
            if (engine_ == Glide)
                goal_ = std::clamp(glideGoal(state_.detectedHz), .91, 1.10);
            if (engine_ == Grip && edge_ > 0) {
                // Brief descending pitch edge, audible even on an in-tune vowel.
                const double phase = double(edge_)/transition_;
                goal_ = std::min(1.15, goal_*(1 + .052*phase*phase));
            }
            state_.targetHz = held_;
        } else if (gate_ < .015) {
            held_ = candidate_ = 0;
            pending_ = edge_ = 0;
            goal_ = 1;
            center_ = trail_ = 0;
        }
        const double speed = engine_ == Glide ? slow_ : edge_ > 0 ? snap_ : stage_ ? stageLock_ : lock_;
        if (edge_ > 0) --edge_;
        ratio_ += (valid ? speed : release_)*(1 + gate_*(goal_-1) - ratio_);
        const float y = reader_.tick(dry, ratio_, held_ ? period_ : 0);
        return formants_.tick(dry, y, ratio_, gate_, engine_);
    }

public:
    explicit GripTune(double rate, int engine = Grip) : detector_(rate), reader_(rate), formants_(rate), rate_(rate),
        attack_(1-std::exp(-1/(rate*.0014))), release_(1-std::exp(-1/(rate*.0011))),
        lock_(1-std::exp(-1/(rate*.0076))),
        periodSmooth_(1-std::exp(-1/(rate*.005))), confirm_(int(rate*.002)),
        transition_(int(rate*.015)), lookahead_(int(std::round(rate*.0035))), engine_(pitchEngine(engine)),
        slow_(1-std::exp(-1/(rate*.022))), glide_(1-std::exp(-1/(rate*.068))),
        snap_(1-std::exp(-1/(rate*.0008))), stage_(engine == Stage),
        keyStride_(std::max(1, int(std::lround(rate*.00533)))), stageLock_(1-std::exp(-1/(rate*.0025))) {
        ClassicParams params;
        params.eps = .14f;
        params.hysteresisCents = 7;
        detector_.setParams(params);
    }

    // Stage shares Grip's pitch processing.
    static int pitchEngine(int engine) { return engine == Stage ? Grip : engine; }
    void select(int engine) {
        stage_ = engine == Stage;
        engine_ = pitchEngine(engine);
        reset();
    }
    void reset() {
        detector_.reset();
        reader_.reset();
        formants_.reset();
        std::fill(lookahead_.begin(), lookahead_.end(), 0.f);
        pos_ = 0;
        state_ = {};
        ratio_ = goal_ = 1;
        period_ = gate_ = power_ = high_ = last_ = 0;
        held_ = candidate_ = 0;
        pending_ = edge_ = 0;
        quiet_ = cooldown_ = 0;
        armed_ = true;
        clearPhrase();
        envelope_ = center_ = trail_ = 0;
        hist_.fill(0);
        autoKey_ = -1;
        keyHop_ = keyCount_ = 0;
        if (!manualKey_) detector_.setKey(-1, false);  // the detected key starts over
    }
    void setKey(int tonic, bool minor) {
        manualKey_ = tonic >= 0;
        const int previous = detector_.keyTonic();
        if (autoKey()) {
            // Automatic: keep the key found so far (the live monitor repeats this call).
            if (previous != autoKey_) detector_.setKey(autoKey_, false);
            if (stage_) return;
        } else {
            detector_.setKey(tonic, minor);
        }
        if (engine_ == Clean && previous != detector_.keyTonic()) center_ = 0;
        if (engine_ == Grip && previous != detector_.keyTonic()) {
            clearPhrase();
            candidate_ = held_ = 0;
        }
    }
    void setOutOfKey(bool on) { detector_.setOutOfKey(on); }
    int keyTonic() const { return detector_.keyTonic(); }
    const TuneState& state() const { return state_; }
    std::int64_t latency() const { return reader_.latency()+lookahead_.size()+formants_.latency(); }
    void process(const float* in, float* out, std::size_t n) {
        for (std::size_t i = 0; i < n; ++i) out[i] = tick(in[i]);
    }
};
} // namespace ta
