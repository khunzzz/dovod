global G_A: (([bool], [str<3>; 2], (str<3>, str<3>)), ([str<3>; 2], str<1>, [str<3>], str<1>, str<3>), [[bool; 4]], str<1>, [bool]) = ((@[false, true, true], ["FCG", "IMU"], ("YSN", "EAR")), (["NOX", "QOV"], "T", @["UJO"; 4], "R", "DBV"), @[[false, false, true, true]; 1], "W", @[false; 2]);
global G_B: [str<3>] = @["XQI", "FAU", "NRT"];
global G_C: u128 = 281871455187348403750393233227949622187_u128;
fn main(mut a: pub [Field; 3], b: call_data(1) bool, c: [bool; 4]) -> pub (str<3>, str<3>) {
    let mut ctx_limit: u32 = 25_u32;
    {
        let d = G_A;
        match d {
            (item_e, item_f, item_g, item_h, item_i) => {
                let j = item_e;
                match j {
                    (item_k, item_l, item_m) => {
                        let n = G_A;
                        match n {
                            (item_o, item_p, item_q, item_r, item_s) => item_e.2,
                        }
                    },
                }
            },
        }
    }
}

