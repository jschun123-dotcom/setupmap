"""소스의 글에서 알아보는 이름들 (결정 093, 이슈 #432). 자리 → 이름 → 그렇게 부르는 꼴들.

두 낱말로 적은 꼴은 붙여 쓰든 띄어 쓰든 밑줄을 넣든 같다(LombScargle, lomb_scargle, "lomb scargle"). 한 낱말로 적은 꼴은 띄어 쓴 것과
다르다("a pass" 는 APASS 가 아니다). ~ 가 붙은 꼴은 다른 뜻으로도 흔해, 같은 파일에 표의 다른 이름이 함께 있을 때만 센다. 1단계의 목록(eval/q74/vocab.py)에서 뜻이 하나인 것을 골라 옮기고 여러 분야의 것을 더했다.
여기 없는 이름은 세지 못한다. 그래서 부른 꾸러미와 주소, 모델 파일처럼 꼴로 알아보는 것을 함께 본다(source_names.py).
"""
WAYS, METHODS, DATA, METRICS, CONCEPTS = 1, 2, 4, 9, 12

_RAW = {
    WAYS: """FITS: astropy io fits|fits header|fits file|cfitsio|fitsio; CCSDS: ccsds; XTCE: xtce; ASCOM: ascom; INDI: indi client|indi server; NMEA 0183: nmea; RINEX: rinex; RTCM: rtcm;
VOTable: votable; ASDF: asdf; WCS: world coordinate system|astropy wcs|wcslib; DICOM: dicom; NIfTI: nifti|nibabel; HL7 FHIR: fhir; BIDS: bids validator|pybids; GTFS: gtfs; GTFS Realtime: gtfs realtime|gtfsrt; NeTEx: netex;
SIRI: siri vm|siri sx|siri et; GeoJSON: geojson; GeoTIFF: geotiff; NetCDF: netcdf; HDF5: hdf5|h5py; GeoPackage: geopackage; FASTA: fasta; FASTQ: fastq; VCF: vcf file|pyvcf|bcftools; SAM/BAM: pysam|samtools|bam file;
CoNLL-U: conllu; Universal Dependencies: universal dependencies; OpenAPI: openapi; Protocol Buffers: protobuf; ONNX: onnx; SPICE 커널: spice kernel|spiceypy|furnsh; TLE: two line element|tle lines|parse tle""",
    METHODS: """SGP4: sgp4|sdp4; Kepler 방정식: kepler equation|keplers equation|solve kepler|eccentric anomaly; Runge-Kutta: runge kutta|rk4|rk45|dormand prince; Kalman Filter: kalman|kalman filter; RANSAC: ransac;
Lomb-Scargle: lomb scargle; Fourier Transform: ~fft|fft2|rfft|fourier transform; 위상 상관: phase correlation|phase cross correlation; 플레이트 솔빙: plate solve|plate solver|plate solving|astrometric solution|solve field;
별 찾기(DAOFIND): daofind|dao star finder; Source Extractor: sextractor|~source extractor; 구경 측광: aperture photometry; PSF 맞춤: psf photometry|psf fitting|fit psf|psf model; 시그마 클리핑: sigma clip|sigma clipping|sigma clipped stats;
드리즐: drizzlepac|drizzle image; 이미지 쌓기: image stacking|stack images|stacking engine; 배경 빼기: background subtraction|background extraction|subtract background; RBF 보간: radial basis function|rbf interpolator; 크리깅: kriging;
스플라인: cubic spline|univariate spline|spline interpolation|bspline; 베이어 풀기: debayer|demosaic; 웨이블릿 변환: wavelet|wavelet transform|pywt; Richardson-Lucy: richardson lucy; 디컨볼루션: deconvolution;
중앙값 필터: median filter|median blur; 합성곱 신경망: convolutional neural network|conv2d; Levenberg-Marquardt: levenberg marquardt|~levmar|mpfit; 최소제곱: least squares|leastsq|lstsq; Nelder-Mead: nelder mead; MCMC: mcmc|emcee|markov chain monte carlo;
Viterbi 복호: viterbi; Reed-Solomon: reed solomon; LDPC: ldpc; 위상 고정 루프: costas loop|phase locked loop; Doppler 보정: doppler shift|doppler correction|doppler; VSOP87: vsop87; 대기 굴절: atmospheric refraction; 세차와 장동: precession|nutation;
정밀 측위(PPP): precise point positioning; RTK 측위: real time kinematic|~rtk; 이온층 모델: klobuchar|ionospheric; 대류층 모델: saastamoinen|tropospheric; Barrowman 방정식: barrowman; 쿼터니언: quaternion; Monte Carlo: monte carlo;
유전 알고리즘: genetic algorithm|cma es|differential evolution; 통과 광도곡선: transit least squares|box least squares|mandel agol|batman transit; 위상 접기: phase fold|folded light curve; HEALPix: healpix|healpy;
옥트리: octree; 쿼드트리: quadtree; 형태학 연산: morphology ex|binary opening|binary closing|binary dilation|binary erosion|morphological opening|morphological closing|get structuring element; Canny 경계: ~canny|canny edge; Hough Transform: hough circles|hough lines|hough transform; Otsu 이진화: otsu|threshold otsu; Watershed: watershed;
Template Matching: ~match template|template matching; SIFT: sift create|sift detector|sift keypoints|sift features; ORB: orb create; 광학 흐름: optical flow; CLAHE: clahe; Lambert 문제: lambert problem|lambert solver|solve lambert; Hohmann 전이: hohmann; 중력 도움: gravity assist|patched conic;
주성분 분석: principal component analysis|incremental pca; k-means: kmeans|k means; DBSCAN: dbscan; Random Forest: random forest|random forest classifier|random forest regressor; Gradient Boosting: gradient boosting|gradient boosting classifier;
XGBoost: xgboost|xgb classifier|xgb regressor; LightGBM: lightgbm|lgbm classifier; CatBoost: catboost; Support Vector Machine: support vector machine|support vector classifier|linear svc; Logistic Regression: logistic regression; Linear Regression: linear regression;
k-NN: k nearest neighbors|kneighbors classifier; Isolation Forest: isolation forest; Gaussian Process: gaussian process|gaussian process regressor; LSTM: lstm|bilstm; GRU: gated recurrent unit|gru cell; Transformer: transformer encoder|transformer decoder|multihead attention|self attention;
Autoencoder: autoencoder|variational autoencoder; GAN: generative adversarial; 확산 모델: diffusion model|ddpm; U-Net: unet|u net; ResNet: resnet|resnet18|resnet34|resnet50|resnet101; VGG: vgg16|vgg19; YOLO: ~yolo|yolov5|yolov8|yolov11; Mask R-CNN: mask rcnn|mask r cnn;
Faster R-CNN: faster rcnn|faster r cnn; Vision Transformer: vision transformer|vit base; Segment Anything: segment anything|medsam; SMOTE: smote; 교차 검증: cross validation|cross val score|stratified k fold|k fold; ARIMA: arima|sarimax; LoRA: lora config|qlora;
DPO: direct preference optimization|dpo trainer; 검색 증강 생성(RAG): retrieval augmented generation; BM25: bm25; Word2Vec: word2vec; TF-IDF: tfidf|tfidf vectorizer; 조건부 무작위장(CRF): conditional random field; Dijkstra: dijkstra; A*: a star search|astar search;
RAPTOR 경로 찾기: raptor algorithm|mcraptor; Smith-Waterman: smith waterman; Burrows-Wheeler: burrows wheeler; Needleman-Wunsch: needleman wunsch; k-mer 분류: kmer size|kmer length|kmer count|count kmers""",
    DATA: """CelesTrak: celestrak; Space-Track: space track; SatNOGS: satnogs; Hipparcos 별 목록: hipparcos; Tycho 별 목록: tycho 2|tycho2; Gaia: gaia dr2|gaia dr3|gaia edr3|gaia archive|gaia catalog; 2MASS: 2mass; Pan-STARRS: panstarrs|pan starrs; SDSS: sloan digital sky survey|skyserver|~sdss;
APASS: apass; UCAC4: ucac4; Digitized Sky Survey: digitized sky survey; Messier 목록: messier; Yale 밝은 별 목록: bright star catalog|bright star catalogue; NASA Exoplanet Archive: exoplanet archive; TESS: tess cut|tesscut|tess lightcurve|tess mission; Kepler 임무: kepler mission|kepler lightcurve;
JWST: jwst; MAST: astroquery mast|mikulski archive; SIMBAD: simbad; VizieR: vizier; AAVSO: aavso; 소행성 센터(MPC): minor planet center|mpcorb; JPL Horizons: jpl horizons|horizons api|horizons query; JPL DE 달력: de405|de421|de430|de440|de440s; NAIF: naif;
SDO: solar dynamics observatory|sdo aia|sdo hmi; HMI SHARP: sharp cea|hmi sharp; GOES: goes xrs|goes xray|goes 16|goes r; NOAA SWPC: swpc; LROC: lroc|lunar reconnaissance orbiter; LOLA: lunar orbiter laser altimeter; Robbins 달 충돌구 목록: robbins crater|lunar crater database;
HiRISE: hirise; CTX: ~context camera; HYG 별 목록: hygdata|hyg database; OpenStreetMap: openstreetmap; NaPTAN: naptan; ERA5: era5; Open-Meteo: open meteo; SRTM: srtm; IGS 정밀 궤도: igs products|sp3 file; ImageNet: ~imagenet|imagenet 1k|ilsvrc; COCO: coco dataset|mscoco|cocoeval; MNIST: mnist;
MIMIC-CXR: mimic cxr; CheXpert: chexpert; NIH ChestX-ray14: chestxray14|chest xray14; TCIA: cancer imaging archive; UniProt: uniprot; Protein Data Bank: protein data bank|rcsb; NCBI: ncbi eutils|~entrez|ncbi taxonomy|ncbi genomes|ncbi datasets; PubMed: ~pubmed|pubmed baseline; GEO: gene expression omnibus; Ensembl: ensembl; KEGG: kegg;
Wikidata: ~wikidata|wikidata sparql; Wikipedia: wikipedia dump; SQuAD: squad v2|squad dataset; GSM8K: gsm8k; MMLU: mmlu""",
    METRICS: """F1 score: f1 score|f1score|fbeta score|macro f1; Precision/Recall: precision score|recall score|precision recall|precision recall curve; Accuracy: accuracy score|balanced accuracy|top1 accuracy; ROC AUC: roc auc|roc auc score|roc curve; PR AUC: average precision score;
IoU: intersection over union|jaccard score|jaccard index|mean iou|miou|iou score; Dice: dice score|dice coefficient|dice coef; mAP: mean average precision|map50; RMSE: rmse|root mean squared error|root mean square; MAE: mean absolute error; MSE: mean squared error;
R²: r2 score; TSS: true skill statistic|true skill score; HSS: heidke skill score; Brier score: brier score|brier score loss; Log loss: ~log loss; Matthews 상관계수: matthews corrcoef; Cohen kappa: cohen kappa|cohen kappa score; Confusion matrix: confusion matrix; Hausdorff 거리: hausdorff;
PSNR: psnr|peak signal noise ratio; SSIM: ssim|structural similarity; BLEU: bleu|sacrebleu; ROUGE: rouge score|rouge l|rouge1; WER: word error rate; Perplexity: ~perplexity|perplexity score|compute perplexity; UAS/LAS: labeled attachment score|las score; FWHM: fwhm; HFR: half flux radius|half flux diameter|~hfr; 신호 대 잡음비: signal to noise|signal noise ratio|~snr;
카이제곱: chi squared|chi square|chisq|reduced chi; BIC/AIC: bayesian information criterion|akaike; DOP: dilution of precision|gdop|pdop|hdop; 비트 오류율: bit error rate; Silhouette: silhouette score; N50: ~n50; 앨런 분산: allan variance|allan deviation; Shannon 다양성: shannon diversity|shannon index""",
    CONCEPTS: """궤도 요소: orbital elements|semi major axis|~mean anomaly; 적경과 적위: right ascension; 방위각과 고도: azimuth elevation|azimuth altitude|alt az; 승교점: ascending node|raan; 근지점과 원지점: perigee|apogee|periapsis|apoapsis|perihelion|aphelion;
율리우스일: julian date|~julian day|mjd; 항성시: sidereal time|sidereal; 황도 좌표: ecliptic; 시차: stellar parallax; 적색편이: ~redshift; 겉보기 등급: apparent magnitude|limiting magnitude|instrumental magnitude; 천문단위: astronomical unit|astronomical units; 광시간: light travel time|~light time;
다크와 플랫 보정: flat field|flat frame|~dark frame|master dark|master flat|bias frame; 플레이트 스케일: plate scale|pixel scale; 스펙트럼 선: emission line|spectral line; 위성 통과(AOS/LOS): acquisition of signal|loss of signal|~next pass; 텔레메트리: ~telemetry; 텔레커맨드: telecommand;
의사거리: pseudorange; 반송파 위상: carrier phase; 이중 차분: double differenced|double differencing; 비추력: specific impulse; 압력 중심: center of pressure|centre of pressure; 공전 주기: orbital period; 달 위상: moon phase|lunar phase; 태양 흑점 활동 영역: solar active region|sunspot|harpnum; 태양 폭발 등급: flare class|x class flare|m class flare;
코로나 질량 방출: coronal mass ejection; 충돌구 축퇴: crater degradation; 디지털 고도 모형: digital elevation model; 지도 투영: ~map projection|~equirectangular|stereographic projection; 클래스 불균형: class imbalance|class weight|imbalanced; 데이터 누수: data leakage; 과적합: overfitting;
데이터 늘리기: data augmentation; 형태소 분석: morphological analysis|morpheme|pos tagging; 개체명 인식: named entity recognition; 토큰화: byte pair encoding|wordpiece|sentencepiece|auto tokenizer; 의존 구문 분석: dependency parsing|dependency parser; 환승: transfer time|transfers txt; 정류장: stop times txt|gtfs stops; 노선 형상: shapes txt;
하운스필드 단위: hounsfield; 관상면과 시상면: sagittal|coronal; 분할 마스크: segmentation mask; 분류군: taxid|taxonomic; 읽기 깊이: read depth|sequencing depth|coverage depth; 어댑터 자르기: adapter trimming|adapter removal; 숙주 제거: host removal""",
}


def _joined(phrase: str) -> str:
    return phrase.replace(" ", "")


# 붙여 쓴 꼴 → (자리, 이름, 혼자서는 믿지 않나, 띄어 써도 되나)
FORMS: dict[str, tuple[int, str, bool, bool]] = {}
for _slot, _text in _RAW.items():
    for _entry in _text.replace("\n", " ").split(";"):
        _name, _, _forms = _entry.partition(":")
        for _form in _forms.split("|"):
            _form = _form.strip()
            _key = _joined(_form.lstrip("~"))
            FORMS[_key] = (_slot, _name.strip(), _form.startswith("~"), " " in _form or _key in FORMS and FORMS[_key][3])  # f1 score 와 f1score 를 함께 적으면 넓은 쪽
LONGEST = 4  # 이어 붙여 볼 낱말의 수
