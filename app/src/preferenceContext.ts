import {createContext,useContext} from 'react'
import {defaultPreferences,formatObserved,formatDistance} from './display'
import type {DisplayPreferences} from './display'
export type PreferenceDocument={values:DisplayPreferences;revision:string;timezones:string[]}
export type PreferenceContextValue=PreferenceDocument&{ready:boolean;error:string;message:string;generation:number;busy:boolean;load:()=>Promise<void>;save:(values:DisplayPreferences,revision:string)=>Promise<boolean>}
export const PreferencesContext=createContext<PreferenceContextValue>({values:defaultPreferences,revision:'',timezones:['system','UTC'],ready:false,error:'',message:'',generation:0,busy:false,load:async()=>{},save:async()=>false})
export function usePreferences(){return useContext(PreferencesContext)}
export function useDisplay(){const {values}=usePreferences();return {date:(v:string|null|undefined,timeOnly=false)=>formatObserved(v,values,timeOnly),distance:(m:number)=>formatDistance(m,values),values}}
