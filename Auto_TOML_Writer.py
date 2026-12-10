import h5py
import toml
from os.path import join
from sys import platform
from mantid.simpleapi import *
import matplotlib.pyplot as plt
import numpy as np
import sans.command_interface.ISISCommandInterface as ici


import importlib


    
import sys
#from bumps.names import FitProblem
#from sasmodels.core import load_model
#from sasmodels.data import load_data
#from sasmodels.bumps_model import Model, Experiment


instrument="ZOOM"

module_name = f"gauss_coil_fit1_{instrument}"

# Import the module
module = importlib.import_module(module_name)

# Access the function
register_fit_functions = getattr(module, "register_fit_functions")

register_fit_functions()


def update_toml_file(input_path, output_path, new_values):
    # Load the existing TOML file
    with open(input_path, 'r') as f:
        config = toml.load(f)

    # Update the specified fields with new values
    if new_values.get('norm_monitor') is not None:
        config['instrument']['configuration']['norm_monitor'] = new_values.get('norm_monitor')
    if new_values.get('trans_monitor') is not None:
        config['instrument']['configuration']['trans_monitor'] = new_values.get('trans_monitor')
    if new_values.get('collimation') is not None:
        config['instrument']['configuration']['collimation_length']= new_values.get('collimation')
    if new_values.get('rear_centre') is not None:
        config['detector']['configuration']['rear_centre'] = new_values.get('rear_centre')
    old_scale = float(config['detector']['configuration']['rear_scale']) 

    if new_values.get('rear_scale') is not None:
        config['detector']['configuration']['rear_scale'] = old_scale/float(new_values.get('rear_scale'))
    if new_values.get('wavelength') is not None:    
        config['binning']['wavelength'] = new_values.get('wavelength')
    if new_values.get('binning') is not None:
        config['binning']['1d_reduction']['binning'] = new_values.get('binning')
    if new_values.get('mask_files') is not None:    
        config['mask']['mask_files'] = new_values.get('mask_files')
    if new_values.get('h1', config['q_resolution']['h1']) is not None: 
        config['q_resolution']['h1'] = new_values.get('h1', config['q_resolution']['h1'])
    if new_values.get('w1', config['q_resolution']['w1']) is not None: 
        config['q_resolution']['w1'] = new_values.get('w1', config['q_resolution']['w1'])
    if new_values.get('h2', config['q_resolution']['h2']) is not None: 
        config['q_resolution']['h2'] = new_values.get('h2', config['q_resolution']['h2'])
    if new_values.get('w2', config['q_resolution']['w2']) is not None: 
        config['q_resolution']['w2'] = new_values.get('w2', config['q_resolution']['w2'])
    

    # Write the updated configuration back to a new TOML file
    with open(output_path, 'w') as f:
        toml.dump(config, f)


def setup_instrument(instrument):
    global detector_string
    global rlow
    global rupp
    global xstart
    global ystart
    global max_iter
    global q1
    global q2    
    global fitparams
    global tieparams
    global I0
    global datafolder
    global filefolder
    global savefolder
    global mask_file
    global wav_min
    global wav_max
    if instrument == "LOQ":
        ici.LOQ()
        detector_string="merged"
        wav_min=2.7
        wav_max=10.5
        
        rlow=60
        rupp=80
        xstart=0.323
        ystart=0.325
        max_iter=30
        #fix fitting range to expected values for polymer standard
        q1=0.009
        q2=0.15  
        I0=55.4
        fitparams=str(I0)+",Rg=57.8,Mw_by_Mn=1.03,Background=0.001"
        tieparams="Mw_by_Mn=1.03,Rg=57.8"
        
        datafolder="\\isis\inst$/NDXZOOM/Instrument/data/cycle_25_5/"
        filefolder='/home/h1110371/Desktop/CrossCalibrationSANS/Loq_Autoreduce/'
        savefolder=filefolder+'/Data/'#
        #8mm maskfile
        mask_file = "/mnt/ceph/instrument/LOQ/CYCLE20244/RB9999999/Xpress_December/USER_LOQ_244C_M3_Changer_Loq_MERGED_log_XB2490274.toml"
        
    elif instrument =="ZOOM":
        ici.ZOOM()
        detector_string="rear"
        rlow=80
        rupp=280
        wav_min=4.3
        wav_max=16.5
        xstart=-0.21
        ystart=-0.026
        max_iter=30
        #fix fitting range to expected values for polymer standard
        q1=0.009
        q2=0.15  
        I0=52.4
        fitparams=str(I0)+",Rg=59.1,Mw_by_Mn=1.03,Background=0.001"
        tieparams="Mw_by_Mn=1.03,Rg=59.1"
        
        datafolder="\\\\isis\\inst$\\NDXZOOM\\Instrument\\data\\cycle_25_5\\"
        filefolder="\\\\isis\\inst$\\NDXZOOM\\user\\users\\XPress\\Honecker_Mar2026\\"
        savefolder=filefolder+'/Data/'#
        #8mm maskfile
        mask_file = "\\\\isis\\inst$\\NDXZOOM\\user\\Masks\\USER_ZOOM_Honecker_4m_GMW+SC_255C_6x6mm_SMALL_beamstop.toml"      
        
    elif instrument =="LARMOR":
        ici.LARMOR()  
        detector_string="rear" 
        

###
#Create auto mask creator based on intensity treshholds
####

#########################################################################################################################
#DATA REDUCTION######DATA REDUCTION######DATA REDUCTION######DATA REDUCTION######DATA REDUCTION######DATA REDUCTION######
#########################################################################################################################


    
#Use ludox for beamcenter   
'''
sampleSANS_Ludox=112265
sampleTRANS_Ludox=112266
DBTrans=112263
canSANS_Ludox=112308
canTrans_Ludox=112277
'''
#RT5
DBTrans=55945
sampleSANS_RT2=55946
sampleTRANS_RT2=55947
canSANS_RT2=55944
canTrans_RT2=55945

def read_nexus_file(filefolder, instrument):
    # Load the file
    workspace = Load(filefolder)

    # Access metadata
    metadata = workspace.getRun()
    if instrument == "LOQ":
    #For loq the actual aperture sizes are missing, there are only nominal values "small" etc. 
    #Ideally this should be a numerical values to set the correct sizes in the TOML for the resolution calculation
        source_slit_size = metadata.getLogData('Aperture_2').value
        sample_slit_size = metadata.getLogData('Height').value
        return source_slit_size, sample_slit_size
        
    elif instrument == "ZOOM":
        detector_position = metadata.getPropertyAsSingleValue('Detector_Position')
        print(detector_position)
        sample_slit_height = metadata.getPropertyAsSingleValue('Sample_Height')
        print(sample_slit_height)
        sample_slit_width = metadata.getPropertyAsSingleValue('Sample_Width')
        print(sample_slit_width)
        
        if metadata.getLogData('PCG_Current_Position').value[-1] =="Guide":#Guide in 4m config

            source_slit_height = metadata.getPropertyAsSingleValue('J2_VGAP')
            print(source_slit_height)
            source_slit_width = metadata.getPropertyAsSingleValue('J2_HGAP')
            print(source_slit_width)
            collimation_position= 4.0          
            return sample_slit_height, sample_slit_width, source_slit_height, source_slit_width, collimation_position
    
    
setup_instrument(instrument)    
wav_range='_'+str(wav_min)+'_'+str(wav_max)

if instrument=="LOQ":
    file=datafolder+instrument+"00{}.nxs".format(sampleSANS_RT2)
else:
    file=datafolder+instrument+"000{}.nxs".format(sampleSANS_RT2)
print(file)
sample_slit_height, sample_slit_width, source_slit_height, source_slit_width, collimation_position=read_nexus_file(file, instrument)


#SANS Data reduction 
def reducerun(sampleSANS,sampleTRANS,canSANS,canTRANS,DBTRANS,thick=1,name=None,bkg=1):
    if name is None:
        name=str(sampleSANS)

    mfile=mask_file            

    if bkg==1:

        ici.TransmissionCan(datafolder+instrument+"000{}.nxs".format(canTRANS),datafolder+instrument+"000{}.nxs".format(DBTRANS))  
        ici.AssignCan(instrument+"000{}.nxs".format(canSANS))    
    ici.Clean()
    
    ici.Set1D()
    ici.MaskFile(mfile)
    ici.AssignSample(datafolder+instrument+"000{}.nxs".format(sampleSANS))
    
    ici.TransmissionSample(datafolder+instrument+"000{}.nxs".format(sampleTRANS),datafolder+instrument+"000{}.nxs".format(DBTRANS))    

    
    ici.WavRangeReduction(None, None)
    #thick=mtd[str(sampleSANS)+"_sans_nxs"].sample().getThickness()
    Scale(mtd[str(sampleSANS)+"_"+detector_string+"_1D"+wav_range],1/thick,"Multiply",OutputWorkspace=str(sampleSANS)+"_"+detector_string+"_1D_new"+wav_range)
    SaveNXcanSAS(mtd[str(sampleSANS)+"_"+detector_string+"_1D_new"+wav_range],join(savefolder,str(sampleSANS)+"_"+detector_string+"_1D_new"+wav_range+".h5"))   
       
       
       
 


reducerun(sampleSANS_RT2,sampleTRANS_RT2,canSANS_RT2,canTrans_RT2,DBTrans,thick=1,name=None,bkg=1) 


def auto_find_mask():
    # Calculate the mean intensity
    mean_intensity = workspace.dataY(0).mean()

    # Identify pixels or lines that deviate from the mean intensity
    deviation_threshold = 3 * workspace.dataY(0).std()  # Example threshold
    mask = workspace.dataY(0) > (mean_intensity + deviation_threshold)

    # Create a mask workspace
    mask_workspace = CreateWorkspace(DataX=workspace.dataX(0), DataY=mask.astype(int), NSpec=1)

    # Apply the mask to the original workspace
    MaskDetectors(Workspace=workspace, MaskedWorkspace=mask_workspace)

    # Save the mask to a file
    SaveMask(workspace, 'path/to/save/mask.xml')



def run_beamstop_finder(workspace):
    # Run the FindBeamCentre algorithm
    centres = ici.FindBeamCentre(rlow,rupp,MaxIter=max_iter, xstart=xstart, ystart=ystart)
   
    print(f"Beam Centre X: {centres.values()}")
    print(centres['pos1'])
    return centres['pos1'], centres['pos2']

beam_centre_x,beam_centre_y = run_beamstop_finder(str(sampleSANS_RT2)+"_"+detector_string+"_1D_new"+wav_range)
print(beam_centre_x)

# Example usage
new_values = {

    'rear_centre': {'x': beam_centre_x, 'y': beam_centre_y},

}


input_path=mask_file
output_path="\\\\isis\\inst$\\NDXZOOM\\user\\Masks\\USER_ZOOM_Honecker_4m_GMW+SC_255C_6x6mm_SMALL_beamstop_autotoml.toml"  

update_toml_file(input_path, output_path, new_values)
mask_file  = output_path

reducerun(sampleSANS_RT2,sampleTRANS_RT2,canSANS_RT2,canTrans_RT2,DBTrans,thick=1,name=None,bkg=1) 

#Fit with Mantid 
def fit_data_with_mantid(ws):
    fitmodel="polyGaussCoil"
    fitstring = "name=" + fitmodel 
    
    Fit(fitstring, ws, Ties=tieparams, StartX=q1, EndX=q2, CreateOutput=True)
    aa = list(mtd[ws + "_Parameters"].row(0).values())
    I0_fit = aa[1]
    scale = I0_fit / I0
    return scale

scale=fit_data_with_mantid(str(sampleSANS_RT2)+"_"+detector_string+"_1D"+wav_range)



'''
pip install sasmodels sasdata matplotlib bumps periodictable
in Ipython window

from sasmodels.data import load_data

# Fitting with Sasview will be possible if bumbs can be installed (not in Idaas curently)
#https://github.com/wpotrzebowski/sasview_scripting/blob/master/sasmodels_fitting.ipynb
def fit_data_with_sasview(data_file):
    data = load_data(data_file)

    # Load the model
    model_name = 'poly_gauss'
    kernel = load_model(model_name)

    # Define the model with fixed parameters
    model = Model(kernel,
              scale=1.0,  # Example fixed parameter
              background=0.0,  # Example fixed parameter
              radius=50.0,  # Example fixed parameter
              length=100.0,  # Example fixed parameter
              length_pd=0.1)  # Example fixed parameter

    # Set the fitting parameters
    model.scale.range(0.1, 10.0)

    # Create the experiment
    experiment = Experiment(data=data, model=model)

    # Create the fit problem
    problem = FitProblem(experiment)

    # Run the fit
    result = problem.solve()

    # Read out the final scale from the fit
    final_scale = result.params['scale'].value
    print(f"Final scale from the fit: {final_scale}")
    return final_scale
'''     



# Example usage
new_values = {
    'norm_monitor': 'M1',
    'trans_monitor': 'M4',

    'rear_centre': {'x': beam_centre_x, 'y': beam_centre_y},
    'wavelength': {'start': wav_min, 'step': 0.03, 'stop': wav_max, 'type': 'Log'},
    'binning': '0.005,-0.09,0.04,-0.04,0.8',
    #'mask_files': ["new_mask_file1.xml", "new_mask_file2.xml"],
    'h1': source_slit_height,
    'w1': source_slit_width,
    'h2': sample_slit_height,
    'w2': sample_slit_width,
    'collimation': collimation_position,
    'rear_scale': scale,
}

input_path=output_path
output_path="\\\\isis\\inst$\\NDXZOOM\\user\\Masks\\USER_ZOOM_Honecker_4m_GMW+SC_255C_6x6mm_SMALL_beamstop_autotoml_final.toml"  
update_toml_file(input_path, output_path, new_values)

mask_file  = output_path

reducerun(sampleSANS_RT2,sampleTRANS_RT2,canSANS_RT2,canTrans_RT2,DBTrans,thick=1,name=None,bkg=1) 